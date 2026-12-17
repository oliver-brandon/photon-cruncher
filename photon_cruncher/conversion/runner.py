"""Read each source once and publish complete, independently reported outputs."""

from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path

from photon_cruncher import __version__
from photon_cruncher.io.loader import TDT_BLOCK_EXTENSIONS, is_tdt_block_path

from .events import MissingEvents, transform_events
from .options import ConversionOptions
from .recordings import read_recording, write_recording
from .split import plan_split, split_recording, stream_group

_RECORDINGS = {".mat", ".h5", ".hdf5"}


def _discover(path: Path, destination: Path, cancel: Callable[[], bool]):
    if path.is_file() and path.suffix.lower() in _RECORDINGS:
        yield path
        return
    if not path.is_dir():
        raise ValueError("Choose a TDT tank, block, MAT or H5 recording.")
    if is_tdt_block_path(path):
        yield path
        return
    # A tank may have saved MAT files beside the raw blocks. Prefer the raw
    # blocks and only treat a folder as a file batch if it contains no blocks.
    blocks, files = [], []
    for folder, children, names in os.walk(path, onerror=_raise_scan_error):
        if cancel():
            return
        current = Path(folder)
        children[:] = sorted(n for n in children if not n.startswith(".")
                             and (current / n) != destination)
        if any(Path(n).suffix.lower() in TDT_BLOCK_EXTENSIONS
               for n in names if not n.startswith(".")):
            children.clear()
            blocks.append(current)
        else:
            files.extend(current / n for n in sorted(names)
                         if not n.startswith(".") and Path(n).suffix.lower() in _RECORDINGS)
    if not blocks and not files:
        raise ValueError("No TDT blocks, MAT or H5 files found.")
    yield from blocks or files


def _raise_scan_error(error: OSError) -> None:
    raise error


def _publish(path: Path, data: dict, format: str, cancel: Callable[[], bool]) -> bool:
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".photon-") as tmp:
        staged = Path(tmp) / path.name
        write_recording(staged, data, format)
        if cancel():
            return False
        try:
            # Atomic create-only publication, including when another job races us.
            os.link(staged, path)
        except OSError as exc:
            if exc.errno not in {errno.EPERM, errno.ENOSYS, errno.ENOTSUP, errno.EXDEV}:
                raise
            # Some external drives do not support hard links.
            with staged.open("rb") as source, path.open("xb") as target:
                try:
                    shutil.copyfileobj(source, target)
                    target.flush()
                except BaseException:
                    target.close()
                    path.unlink(missing_ok=True)
                    raise
    return True


def _prepare(raw, source, side, options):
    data = split_recording(raw, side, options.task, options.dual_fiber) if side else raw
    # Apply channel selection before PRL auto-detection. TTL groups remain
    # independent of stream selection, including when only A signals are kept.
    streams = data.get("streams", {})
    keep = {"A": options.streams_a, "B": options.streams_b, "C": options.streams_c}
    filtered = {key for key in streams if not keep.get(stream_group(key), True)}
    for key in filtered:
        del streams[key]
    ttl_side = side
    if not side and options.infusion == "prl" and options.ttl_side != "auto":
        ttl_side = options.ttl_side
    warnings = []
    if options.epocs:
        warnings = transform_events(
            data, infusion=options.infusion, swap_on_off=options.swap_on_off,
            side=ttl_side, dual_fiber=options.dual_fiber, sa_ttl_side=options.sa_ttl_side,
        )
    # Source epocs may be excluded after supplying timestamps for new events.
    excluded = {"streams": set(options.exclude_streams), "epocs": set(options.exclude_epocs)}
    if options.remove_fi:
        excluded["streams"].update(("Fi1r", "Fi1d", "Fi2r", "Fi2d"))
    if options.remove_cameras:
        excluded["epocs"].update(("Cam1", "Cam2"))
    if options.remove_tick:
        excluded["epocs"].add("Tick")
    removed = {}
    for category, names in excluded.items():
        stores = data.get(category, {})
        dropped = names.intersection(stores)
        for name in dropped:
            del stores[name]
        if category == "streams":
            dropped.update(filtered)
            if filtered and not any(stream_group(key) for key in stores):
                warnings.append("No photometry channels remain after filtering. Check the stream selections.")
        if side:
            dropped.update(raw.get(category, {}).keys() - stores.keys())
        removed[category] = sorted(dropped)
    if not any(data.get(k) for k in ("streams", "epocs", "scalars", "snips")):
        raise ValueError("No stores remain after applying the conversion options.")
    record = {
        "version": __version__, "source": str(source), "side": side or "",
        "options": options.to_dict(), "removed": removed, "warnings": warnings,
    }
    # A JSON string works equally well in a MATLAB struct and HDF5 and can
    # carry a prior conversion's source without introducing extra files.
    if "photonConversion" in data:
        previous = data["photonConversion"]
        try:
            record["previous"] = json.loads(previous)
        except (ValueError, TypeError):
            raise ValueError("Cannot preserve unrecognized photonConversion metadata.") from None
    data["photonConversion"] = json.dumps(record, allow_nan=False, ensure_ascii=False)
    return data, warnings


def convert_sources(
    paths: Iterable[str | Path], output_dir: str | Path, options: ConversionOptions,
    *, cancel_requested: Callable[[], bool] = lambda: False,
    progress_callback: Callable[[int, int, str], None] | None = None,
) -> dict:
    """Convert blocks or existing exports without overwriting any existing recording."""
    options.validate_for_run()
    if not output_dir or not str(output_dir).strip():
        raise ValueError("Choose an output folder.")
    destination = Path(output_dir).expanduser().resolve()
    if isinstance(paths, (str, Path)):
        paths = [paths]
    results = {"converted": [], "skipped": [], "errors": [], "cancelled": False}
    sources = {}
    for path in paths:
        if cancel_requested():
            break
        try:
            if not path or not str(path).strip():
                raise ValueError("Choose an input recording.")
            for source in _discover(Path(path).expanduser().resolve(), destination, cancel_requested):
                sources[source.resolve()] = None
        except (OSError, ValueError) as exc:
            results["errors"].append({"source": str(path), "reason": str(exc)})
    if not sources and not results["errors"] and not cancel_requested():
        raise ValueError("Choose at least one input recording.")
    plans = {}
    for source in sources:
        stem = source.name if source.is_dir() else source.stem
        try:
            if source.is_dir() and (source == destination or source in destination.parents):
                raise ValueError("Choose a destination outside the raw TDT block.")
            plans[source] = plan_split(stem, options.task) if options.split else [(None, stem)]
        except ValueError as exc:
            results["errors"].append({"source": str(source), "reason": str(exc)})
    counts = Counter(stem.casefold() for plan in plans.values() for _, stem in plan)
    if plans:
        destination.mkdir(exist_ok=True, parents=True)
    for index, (source, outputs) in enumerate(plans.items()):
        if cancel_requested():
            break
        if progress_callback:
            progress_callback(index, len(plans), f"Reading {source.name}")
        pending = []
        for side, stem in outputs:
            folder = destination
            if counts[stem.casefold()] > 1:
                identity = hashlib.sha256(str(source).encode("utf-8")).hexdigest()[:12]
                folder = destination / f"{stem}--{identity}"
            path = folder / f"{stem}.{options.format}"
            entry = {"source": str(source), "side": side, "path": str(path)}
            if os.path.lexists(path):
                results["skipped"].append({**entry, "reason": f"Already exists: {path.name}"})
            else:
                pending.append((entry, path))
        if not pending or cancel_requested():
            continue
        try:
            raw = read_recording(source, streams=options.streams, epocs=options.epocs,
                                 snips=options.snips, scalars=options.scalars)
        except Exception as exc:
            results["errors"].append({"source": str(source), "reason": str(exc)})
            continue
        for entry, path in pending:
            if cancel_requested():
                break
            try:
                if progress_callback:
                    progress_callback(index, len(plans), f"Writing {path.name}")
                data, warnings = _prepare(raw, source, entry["side"], options)
                if path.parent.is_symlink():
                    raise ValueError("Choose a destination without redirected output subfolders.")
                path.parent.mkdir(exist_ok=True)
                if cancel_requested() or not _publish(path, data, options.format, cancel_requested):
                    break
                results["converted"].append({**entry, "warnings": warnings})
            except (FileExistsError, MissingEvents) as exc:
                results["skipped"].append({**entry, "reason": str(exc)})
            except Exception as exc:  # A bad block must not prevent later conversions.
                results["errors"].append({**entry, "reason": str(exc)})
            finally:
                data = None
        del raw
    results["cancelled"] = cancel_requested()
    return results
