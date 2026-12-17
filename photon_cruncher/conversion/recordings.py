"""Recording interchange for conversion.

MAT files contain a TDTbin2mat-style ``data`` struct, written in MATLAB v5
format. HDF5 files use a Photon Cruncher hierarchy rooted at ``/data``. They
are ordinary HDF5, not MATLAB v7.3 MAT files. Numeric arrays retain their
shapes in HDF5; MAT files are loaded with singleton dimensions squeezed, in
keeping with Photon Cruncher's existing MATLAB loader.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
import re
import warnings
from typing import Any

import numpy as np
from scipy.io import loadmat, savemat

from photon_cruncher.io.loader import normalize_tdt_name

_SCHEMA = "photon-cruncher-recording-v1"
_CATEGORIES = ("streams", "epocs", "snips", "scalars")


def _plain(value: Any) -> Any:
    if isinstance(value, (datetime, date, time, timedelta, Decimal, Path)):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if hasattr(value, "_fieldnames"):
        return {name: _plain(getattr(value, name)) for name in value._fieldnames}
    if isinstance(value, np.ndarray) and value.dtype.names:
        return {name: _plain(value[name]) for name in value.dtype.names}
    if isinstance(value, np.ndarray) and value.dtype == object:
        result = np.empty(value.shape, dtype=object)
        for index in np.ndindex(value.shape):
            result[index] = _plain(value[index])
        return result
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    if isinstance(value, np.generic):
        return value.item()
    return value


def read_recording(path: Path, *, streams: bool = True, epocs: bool = True,
                   snips: bool = False, scalars: bool = False) -> dict:
    """Read a TDT block or supported converted file, retaining source fields."""
    path = Path(path)
    selected = [name for name, enabled in zip(_CATEGORIES, (streams, epocs, snips, scalars)) if enabled]
    omitted = set(_CATEGORIES) - set(selected)
    if path.is_dir():
        import tdt

        source = tdt.read_block(str(path), evtype=selected)
        data = _plain(source)
        for category in _CATEGORIES:
            stores = data.get(category)
            if not isinstance(stores, dict):
                continue
            renamed = {}
            for name, entry in stores.items():
                # The TDT Python reader represents a digit-leading store as
                # _465A, while MATLAB uses x465A as its valid struct field.
                key = normalize_tdt_name(name)
                if key in renamed:
                    raise ValueError(f"Duplicate normalized {category} store name: {key}")
                if key != name and isinstance(entry, dict) and entry.get("name") == name:
                    entry["name"] = key
                renamed[key] = entry
            data[category] = renamed
    elif path.suffix.lower() == ".mat":
        obj = loadmat(path, variable_names=["data"], squeeze_me=True, struct_as_record=False)
        if "data" not in obj:
            raise ValueError("Expected a top-level data structure in the MAT file")
        data = _plain(obj["data"])
    elif path.suffix.lower() in {".h5", ".hdf5"}:
        data = read_h5(path, omit=omitted)
    else:
        raise ValueError(f"Unsupported recording: {path}")
    if not isinstance(data, dict):
        raise ValueError("The recording data must be a structure")
    for category in omitted:
        data.pop(category, None)
    for category in selected:
        if category in data and not isinstance(data[category], dict):
            raise ValueError(f"Expected a structure of named {category} stores.")
    return data


def _write_h5(parent: Any, name: str, value: Any) -> None:
    import h5py

    if not name or "/" in name or name in {".", ".."}:
        raise ValueError(f"Unsupported HDF5 field name: {name!r}")
    if isinstance(value, Mapping):
        group = parent.create_group(name)
        for key, item in value.items():
            _write_h5(group, str(key), item)
    elif value is None:
        group = parent.create_group(name)
        group.attrs["kind"] = "none"
    elif isinstance(value, (list, tuple)):
        group = parent.create_group(name)
        group.attrs["kind"] = "list"
        for index, item in enumerate(value):
            _write_h5(group, str(index), item)
    else:
        array = np.asarray(value)
        if array.dtype.kind == "O":
            if array.ndim == 0:
                raise ValueError(f"Unsupported HDF5 value in {name}: {type(value).__name__}")
            group = parent.create_group(name)
            group.attrs["kind"] = "object-array"
            group.attrs["shape"] = array.shape
            for index, item in enumerate(array.flat):
                _write_h5(group, str(index), item)
        elif array.dtype.kind == "U":
            encoded = array.astype(h5py.string_dtype("utf-8"))
            dataset = parent.create_dataset(name, data=encoded)
            dataset.attrs["kind"] = "unicode"
        elif array.dtype.kind in "biufcS":
            parent.create_dataset(name, data=value)
        else:
            raise ValueError(f"Unsupported HDF5 value in {name}: {array.dtype}")


def _read_h5_item(item: Any) -> Any:
    import h5py

    if isinstance(item, h5py.Dataset):
        if item.attrs.get("kind") == "unicode":
            return item.asstr()[()]
        return item[()]
    kind = item.attrs.get("kind")
    if kind == "none":
        return None
    if kind == "list":
        return [_read_h5_item(item[str(i)]) for i in range(len(item))]
    if kind == "object-array":
        shape = tuple(item.attrs["shape"])
        arr = np.empty(shape, dtype=object)
        for i in range(arr.size):
            arr.flat[i] = _read_h5_item(item[str(i)])
        return arr
    return {name: _read_h5_item(child) for name, child in item.items()}


def read_h5(path: Path, *, omit: set[str] | None = None) -> dict:
    import h5py

    with h5py.File(path, "r") as source:
        if source.attrs.get("schema") != _SCHEMA or "data" not in source:
            raise ValueError("Unsupported HDF5 recording schema")
        root = source["data"]
        if not isinstance(root, h5py.Group) or "kind" in root.attrs:
            raise ValueError("Invalid HDF5 recording structure")
        return {key: _read_h5_item(root[key]) for key in root if not omit or key not in omit}


def _validate_mat(value: Any, location: str = "data") -> None:
    """Refuse fields scipy would silently omit or cannot serialize."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,62}", key):
                raise ValueError(f"Invalid MATLAB field name at {location}: {key!r}")
            _validate_mat(item, f"{location}.{key}")
    elif isinstance(value, np.ndarray):
        if value.dtype.names:
            raise ValueError(f"Unsupported structured MATLAB array at {location}")
        if value.dtype.kind == "O":
            for index, item in enumerate(value.flat):
                _validate_mat(item, f"{location}[{index}]")
        elif value.dtype.kind not in "biufcSU":
            raise ValueError(f"Unsupported MATLAB value at {location}: {value.dtype}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _validate_mat(item, f"{location}[{index}]")
    elif not isinstance(value, (str, bytes, bool, int, float, complex, np.generic)):
        raise ValueError(f"Unsupported MATLAB value at {location}: {type(value).__name__}")


def write_recording(path: Path, data: dict, format: str) -> None:
    """Write to an exact path. The caller controls exclusive publication."""
    if format == "mat":
        _validate_mat(data)
        # TDTbin2mat uses channel-by-sample rows and column-vector epocs.
        # Reshape views only, leaving shared source arrays unchanged.
        if "streams" in data:
            data = {**data, "streams": {k: dict(v) for k, v in data["streams"].items()}}
            for stream in data["streams"].values():
                samples = stream.get("data")
                if samples is not None and np.ndim(samples) == 1:
                    stream["data"] = np.asarray(samples).reshape(1, -1)
                if "start_time" in stream:
                    stream.setdefault("startTime", stream["start_time"])
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            with Path(path).open("wb") as target:
                savemat(target, {"data": data}, long_field_names=True, oned_as="column")
    elif format == "h5":
        import h5py

        with h5py.File(path, "w") as target:
            target.attrs["schema"] = _SCHEMA
            _write_h5(target, "data", data)
    else:
        raise ValueError(f"Unsupported output format: {format}")
