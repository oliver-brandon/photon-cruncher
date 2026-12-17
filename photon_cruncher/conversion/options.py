"""Validated, portable conversion choices shared by the desktop and CLI."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields


@dataclass(frozen=True)
class ConversionOptions:
    format: str = "mat"
    streams: bool = True
    epocs: bool = True
    scalars: bool = False
    snips: bool = False
    remove_fi: bool = True
    remove_cameras: bool = False
    remove_tick: bool = False
    exclude_streams: tuple[str, ...] = ()
    exclude_epocs: tuple[str, ...] = ()
    split: bool = False
    task: str = "prl"
    dual_fiber: bool = False
    infusion: str = "none"
    ttl_side: str = "auto"
    swap_on_off: bool = False
    timestamps_dir: str = ""

    def __post_init__(self) -> None:
        for field in fields(self):
            if isinstance(field.default, bool) and not isinstance(getattr(self, field.name), bool):
                raise ValueError(f"{field.name} must be true or false.")
        for key, choices in (
            ("format", ("mat", "h5")),
            ("infusion", ("none", "prl", "wheel", "wd", "prl-to-sa")),
            ("task", ("prl", "self-admin", "vto")),
            ("ttl_side", ("auto", "A", "C")),
        ):
            if getattr(self, key) not in choices:
                raise ValueError(f"{key} must be one of {', '.join(choices)}.")
        if not isinstance(self.timestamps_dir, str):
            raise ValueError("The timestamp folder must be a path.")
        for key in ("exclude_streams", "exclude_epocs"):
            names = getattr(self, key)
            if not isinstance(names, (list, tuple)) or not all(
                isinstance(n, str) and n.strip() for n in names
            ):
                raise ValueError(f"{key} must be a list of store names.")
            object.__setattr__(self, key, tuple(dict.fromkeys(n.strip() for n in names)))

    @classmethod
    def from_dict(cls, values: dict) -> ConversionOptions:
        if not isinstance(values, dict):
            raise ValueError("Conversion options must be an object.")
        unsupported = set(values) - {f.name for f in fields(cls)}
        if unsupported:
            raise ValueError(f"Unknown conversion options: {', '.join(sorted(unsupported))}")
        return cls(**values)

    def to_dict(self) -> dict:
        values = asdict(self)
        for key in ("exclude_streams", "exclude_epocs"):
            values[key] = list(values[key])
        return values

    def validate_for_run(self) -> None:
        # An unfinished settings edit may persist, but cannot produce a recording.
        if not any((self.streams, self.epocs, self.snips, self.scalars)):
            raise ValueError("Select at least one data category to keep.")
        if not self.epocs and (self.infusion != "none" or self.swap_on_off):
            raise ValueError("Keep epocs to create or adjust TTLs.")
        if self.infusion == "wd" and not self.timestamps_dir.strip():
            raise ValueError("Choose a folder with left and right cup timestamp CSVs.")
        if self.split and self.infusion in ("prl", "prl-to-sa") and self.task != "prl":
            raise ValueError("Use the PRL split layout for PRL source events.")
        if self.split and self.infusion == "wheel":
            raise ValueError("Infuse Cam1 wheel notes on a single recording after splitting.")
