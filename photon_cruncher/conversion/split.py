"""Split the two-animal filename and side-specific TDT stores.

The filename conventions follow mat2mats.m: PRL and self-administration use
animal_task_treatment pairs, while VTO uses animal_task pairs.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import re


_TASKS = {"prl", "self-admin", "vto"}
_PHOTOMETRY = re.compile(r"[x_]?[0-9]{3}([ABC])", re.IGNORECASE)


def stream_group(name: str) -> str | None:
    """Recognize TDT wavelength stores without matching arbitrary suffixes."""
    match = _PHOTOMETRY.fullmatch(name)
    return match.group(1).upper() if match else None


_SIDE_EPOCS = {
    "prl": {
        "A": {"Pe1_", "St1_", "IL1_", "CL1_"},
        "C": {"Pe2_", "St2_", "IL2_", "CL2_"},
    },
    "self-admin": {
        "A": {"aRL_", "aRw_", "aHL_", "aLL_"},
        "C": {"bRL_", "bRw_", "bHL_", "bLL_"},
    },
    "vto": {
        "A": {"Rw1_", "St1_", "RL1_", "HL1_", "Cam1"},
        "C": {"Rw2_", "St2_", "RL2_", "HL2_", "Cam2"},
    },
}
_DERIVED = {
    side: {f"{label}{side}" for label in ("cRew", "cNoRew", "iRew", "iNoRew", "cueCor", "cueInc")}
    for side in ("A", "C")
}


def plan_split(name: str, task: str) -> list[tuple[str, str]]:
    """Return side and output stem for each non-empty animal."""
    if task not in _TASKS:
        raise ValueError(f"Unsupported split task: {task!r}")
    if not isinstance(name, str) or not name or "/" in name or "\\" in name:
        raise ValueError("Expected a recording filename without a directory.")
    stem = Path(name).stem if name.lower().endswith((".mat", ".h5", ".hdf5")) else name
    tokens = stem.split("_")
    width = 2 if task == "vto" else 3
    if len(tokens) < 2 * width or any(not token for token in tokens[: 2 * width]):
        pattern = "ID1_Task1_ID2_Task2" if task == "vto" else "ID1_Task1_Treatment1_ID2_Task2_Treatment2"
        raise ValueError(
            f"Invalid filename for {task.upper()} splitting. Expected {pattern}. "
            "For a single animal, turn off splitting or use Empty for the unused ID."
        )
    result = [
        (side, "_".join(tokens[start : start + width]))
        for side, start in (("A", 0), ("C", width))
        if tokens[start].casefold() != "empty"
    ]
    if not result:
        raise ValueError("Both animal slots are Empty.")
    if len({stem.casefold() for _, stem in result}) != len(result):
        raise ValueError("Both animals resolve to the same output name.")
    return result


def _copy_mappings(value):
    if isinstance(value, Mapping):
        return {key: _copy_mappings(item) for key, item in value.items()}
    return value


def split_recording(data: dict, side: str, task: str, dual_fiber: bool) -> dict:
    """Return a side-isolated copy, sharing unmodified numerical arrays."""
    if side not in {"A", "C"}:
        raise ValueError("Split side must be A or C.")
    if task not in _TASKS:
        raise ValueError(f"Unsupported split task: {task!r}")
    if not isinstance(dual_fiber, bool):
        raise ValueError("dual_fiber must be a boolean.")
    opposite = "C" if side == "A" else "A"
    result = _copy_mappings(data)
    streams = result.get("streams", {})
    epocs = result.get("epocs", {})
    if not isinstance(streams, dict) or not isinstance(epocs, dict):
        raise ValueError("Recording streams and epocs must be mappings.")

    # Generic 'levers' may already contain both animals' data. MATLAB assigns
    # the same unlabelled name in separate infusion modes, so we cannot safely
    # infer which animal created it if other-side events are present.
    if task == "prl" and "levers" in epocs:
        if any(key in epocs for key in _SIDE_EPOCS["prl"][opposite]):
            raise ValueError(
                "Cannot safely split a PRL recording with an existing unlabelled "
                "'levers' epoc and other-side events. Split before PRL infusion."
            )

    if not dual_fiber:
        other_signals = {name for name in streams if stream_group(name) == opposite}
        if other_signals and not any(stream_group(name) == side for name in streams):
            raise ValueError(f"No photometry streams for side {side}. Check the filename or mark that ID Empty.")
        for key in other_signals:
            del streams[key]
    # Some blocks carry stores from more than one task. Keep shared camera
    # notes unless this is a VTO layout with side-specific cameras.
    remove = set(_DERIVED[opposite])
    for layout in _SIDE_EPOCS.values():
        remove.update(layout[opposite])
    if task != "vto":
        remove.difference_update({"Cam1", "Cam2"})
    for key in remove:
        epocs.pop(key, None)
    return result
