"""Task-specific event derivation for converted TDT recordings.

Rules are derived from the lab's MATLAB tank2mat helper scripts. The caller
owns this dictionary and must supply its own copy of the nested containers.
"""

from __future__ import annotations

import csv
from pathlib import Path

import numpy as np


class MissingEvents(ValueError):
    """A requested transformation cannot be applied to this recording."""


def _onsets(epocs: dict, name: str) -> np.ndarray:
    event = epocs.get(name) or {}
    values = np.asarray(event.get("onset", []), dtype=float).reshape(-1)
    return values[np.isfinite(values) & (values != 0)]


def _new_epoc(name: str, onsets: np.ndarray, value: int, duration: float = 1) -> dict:
    return {"name": name, "onset": onsets, "offset": onsets + duration,
            "data": np.full(onsets.shape, value, dtype=float)}


def _put(epocs: dict, additions: dict) -> None:
    duplicates = set(epocs) & set(additions)
    if duplicates:
        raise MissingEvents("Derived epocs already exist: " + ", ".join(sorted(duplicates)))
    epocs.update(additions)


def _prl(data: dict, side: str | None, dual_fiber: bool) -> list[str]:
    epocs = data.setdefault("epocs", {})
    streams = data.get("streams", {})
    fibers = {s for s in ("A", "C") if "x405" + s in streams}
    if side is None:
        candidates = {s for s, n in (("A", "St1_"), ("C", "St2_")) if _onsets(epocs, n).size}
        if not candidates:
            raise MissingEvents("Missing or empty PRL cue epocs St1_ and St2_.")
        if not dual_fiber and len(fibers) == 1:
            side = next(iter(fibers))
        elif len(candidates) == 1:
            side = next(iter(candidates))
        else:
            raise MissingEvents("Both PRL cue sides are active. Choose TTL side A or C, or split by animal.")
    number = "1" if side == "A" else "2"
    cue_name = "St" + number + "_"
    if not _onsets(epocs, cue_name).size:
        raise MissingEvents(f"Missing or empty PRL cue epoc {cue_name}.")
    # The reference checks for a usable cue, then uses the original cue
    # vector (including time zero) for strictly preceding cue matches.
    cue = np.asarray(epocs[cue_name]["onset"], dtype=float).reshape(-1)
    cue = cue[np.isfinite(cue)]
    correct = _onsets(epocs, "CL" + number + "_")
    incorrect = _onsets(epocs, "IL" + number + "_")
    pellets = np.sort(_onsets(epocs, "Pe" + number + "_"))
    warnings = []
    if not correct.size and not incorrect.size:
        warnings.append(f"No lever responses recorded for side {side}.")
    elif not pellets.size:
        warnings.append(f"No pellet timestamps for side {side}. All responses are classified as unrewarded.")
    additions = {}
    for values, rewarded_name, unrewarded_name, rewarded_id, unrewarded_id in (
        (correct, "cRew", "cNoRew", 1, 2),
        (incorrect, "iRew", "iNoRew", 3, 4),
    ):
        rewarded = np.searchsorted(pellets, values + 2, side="right") > np.searchsorted(pellets, values)
        additions[rewarded_name + side] = _new_epoc(rewarded_name + side, values[rewarded], rewarded_id)
        additions[unrewarded_name + side] = _new_epoc(unrewarded_name + side, values[~rewarded], unrewarded_id)
    additions["levers"] = _new_epoc("levers", np.sort(np.concatenate((correct, incorrect))), 1)
    # MATLAB uses the final cue in its original order preceding each lever.
    for label, values, code in (("cueCor", correct, 5), ("cueInc", incorrect, 6)):
        if np.all(np.diff(cue) >= 0):
            indices = np.searchsorted(cue, np.sort(values)) - 1
            selected = cue[indices[indices >= 0]]
        else:
            selected = np.asarray([cue[cue < t][-1] for t in np.sort(values) if np.any(cue < t)])
        additions[label + side] = _new_epoc(label + side, selected, code)
    _put(epocs, additions)
    data.setdefault("analysis", {})["pipelineVersion"] = "2026-05-corrected"
    return warnings


def _wheel(epocs: dict) -> None:
    names = ("onWheel", "offWheel", "runStart", "runStop")
    notes = (epocs.get("Cam1") or {}).get("notes")
    if not isinstance(notes, dict) or "index" not in notes or "ts" not in notes:
        raise MissingEvents("Wheel infusion requires Cam1 notes index and timestamps.")
    indices = np.asarray(notes["index"]).reshape(-1)
    timestamps = np.asarray(notes["ts"], dtype=float).reshape(-1)
    if len(indices) != len(timestamps) or not np.isfinite(timestamps).all():
        raise MissingEvents("Cam1 notes need one finite timestamp per index.")
    if not np.isin(indices, [1, 2, 3, 4]).any():
        raise MissingEvents("No wheel note indices 1–4 were found in Cam1.")
    additions = {}
    for code, name in enumerate(names, 1):
        values = timestamps[indices == code]
        additions[name] = _new_epoc(name, values, code, .01)
    _put(epocs, additions)


def _wd(epocs: dict, name: str, directory: Path | None) -> None:
    if directory is None:
        raise MissingEvents("Cup infusion requires a timestamp CSV directory.")
    additions = {}
    for label, suffix, start, stop in (("lApp", "leftCup", "LeftStart", "LeftStop"),
                                       ("rApp", "rightCup", "RightStart", "RightStop")):
        path = directory / f"{name}_{suffix}.csv"
        try:
            with path.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                if not {start, stop}.issubset(reader.fieldnames or ()):
                    raise MissingEvents(f"Missing required columns in {path.name}.")
                rows = list(reader)
                onset = np.array([float(row[start]) for row in rows])
                offset = np.array([float(row[stop]) for row in rows])
                if not np.all(np.isfinite(onset) & np.isfinite(offset) & (onset <= offset)):
                    raise MissingEvents(f"Invalid start or stop time in {path.name}.")
                additions[label] = {"onset": onset, "offset": offset}
        except OSError as exc:
            raise MissingEvents(f"Cannot read timestamp file {path.name}: {exc}") from exc
        except (TypeError, ValueError) as exc:
            if isinstance(exc, MissingEvents):
                raise
            raise MissingEvents(f"Invalid cup timestamp in {path.name}: {exc}") from exc
    _put(epocs, additions)


def transform_events(data: dict, *, infusion: str, swap_on_off: bool, side: str | None,
                     dual_fiber: bool, name: str, timestamps_dir: Path | None) -> list[str]:
    """Derive requested epocs in-place and return user-visible warnings."""
    if side not in (None, "A", "C"):
        raise ValueError("side must be A, C or None")
    if infusion not in ("none", "prl", "wheel", "wd", "prl-to-sa"):
        raise ValueError(f"Unsupported infusion: {infusion}")
    epocs = data.setdefault("epocs", {})
    warnings = []
    if infusion == "prl":
        warnings = _prl(data, side, dual_fiber)
    elif infusion == "wheel":
        _wheel(epocs)
    elif infusion == "wd":
        _wd(epocs, name, timestamps_dir)
    elif infusion == "prl-to-sa":
        if side == "C":
            raise MissingEvents("The MATLAB PRL-to-SA script supports TTL side A only.")
        mapping = {"aRw_": "St1_", "aRL_": "IL1_", "aLL_": "CL1_"}
        missing = [source for source in mapping.values() if source not in epocs]
        if missing:
            raise MissingEvents("PRL-to-SA needs " + ", ".join(missing))
        _put(epocs, {target: {**epocs[source], "name": target} for target, source in mapping.items()})
    if swap_on_off:
        groups = (("IL1_", ("St1_", "CL1_", "IL1_")), ("aRL_", ("aRw_", "aRL_", "aLL_")),
                  ("IL2_", ("St2_", "CL2_", "IL2_")), ("bRL_", ("bRw_", "bRL_", "bLL_")))
        if not any(trigger in epocs for trigger, _ in groups):
            raise MissingEvents("No matching PRL or self-administration TTL group for offset substitution.")
        for trigger, names in groups:
            if trigger not in epocs:
                continue
            for key in names:
                if key not in epocs and key.startswith("CL"):
                    continue
                if key not in epocs or "offset" not in epocs[key]:
                    raise MissingEvents(f"Cannot use offsets as onsets: {key} is missing its offset.")
                offsets = np.asarray(epocs[key]["offset"], dtype=float)
                if offsets.size != np.size(epocs[key].get("onset", [])) or not np.isfinite(offsets).all():
                    raise MissingEvents(f"{key} needs one finite offset per onset for offset substitution.")
                epocs[key] = {**epocs[key], "onset": epocs[key]["offset"]}
    return warnings
