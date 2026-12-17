"""Conversion options and named presets in the application's native settings."""

from __future__ import annotations

import getpass
import hashlib
import json
import tempfile
from contextlib import contextmanager
from pathlib import Path
import threading
from typing import Any

from PySide6.QtCore import QLockFile, QSettings

from photon_cruncher.conversion.options import ConversionOptions

_KEY = "conversion/preferences_v1"
_LOCK = threading.RLock()


def _settings() -> QSettings:
    # Explicit names make this independent of whether a QApplication exists.
    return QSettings("PhotonCruncher", "PhotonCruncher")


def _name(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("Preset name must be text.")
    name = value.strip()
    if not name or len(name) > 100 or any(ord(ch) < 32 for ch in name):
        raise ValueError("Preset name must be 1–100 characters without control characters.")
    if name.casefold() == "custom":
        raise ValueError("'Custom' is reserved for unsaved options.")
    return name


def _saved_options(values: dict) -> dict:
    """Retire the old event creators without invalidating the user's other settings."""
    if isinstance(values, dict):
        values = values.copy()
        values.pop("timestamps_dir", None)
        if values.get("infusion") in ("wheel", "wd"):
            values["infusion"] = "none"
    return ConversionOptions.from_dict(values).to_dict()


def _decode(settings: QSettings) -> dict:
    raw = settings.value(_KEY, "")
    defaults = ConversionOptions.from_dict({}).to_dict()
    if not raw:
        return {"options": defaults, "presets": {}, "selected": "", "output_dir": ""}
    try:
        data = json.loads(str(raw))
        if not isinstance(data, dict) or not isinstance(data.get("presets"), dict):
            raise ValueError("Expected an object with presets.")
        presets = {
            _name(name): _saved_options(options)
            for name, options in data["presets"].items()
        }
        options = _saved_options(data.get("options", {}))
        selected = data.get("selected", "")
        output_dir = data.get("output_dir", "")
        if not isinstance(selected, str) or not isinstance(output_dir, str):
            raise ValueError("Invalid selection or destination.")
        if selected not in presets or presets[selected] != options:
            selected = ""
        return {"options": options, "presets": presets, "selected": selected, "output_dir": output_dir}
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read saved conversion settings: {exc}") from exc


def _write(settings: QSettings, data: dict) -> None:
    settings.setValue(_KEY, json.dumps(data, ensure_ascii=False, sort_keys=True))
    settings.sync()
    if settings.status() != QSettings.Status.NoError:
        raise OSError("Could not save conversion settings.")


@contextmanager
def _locked_settings():
    # QSettings synchronizes writes, but a read-modify-write of one JSON value
    # also needs a lock shared by the desktop app and CLI processes.
    with _LOCK:
        settings = _settings()
        identity = f"{getpass.getuser()}:{settings.fileName()}"
        key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        lock = QLockFile(str(Path(tempfile.gettempdir()) / f"photon-conversion-{key}.lock"))
        if not lock.tryLock(5000):
            raise OSError("Conversion settings are busy. Try again.")
        try:
            settings.sync()
            if settings.status() != QSettings.Status.NoError:
                raise OSError("Could not read conversion settings.")
            yield settings
        finally:
            lock.unlock()


def load_preferences() -> dict:
    with _locked_settings() as settings:
        return _decode(settings)


def save_preferences(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Conversion settings must be an object.")
    with _locked_settings() as settings:
        data = _decode(settings)
        if "options" in payload:
            data["options"] = ConversionOptions.from_dict(payload["options"]).to_dict()
        if "output_dir" in payload:
            if not isinstance(payload["output_dir"], str):
                raise ValueError("Output folder must be text.")
            data["output_dir"] = payload["output_dir"]
        if "save_preset" in payload and "delete_preset" in payload:
            raise ValueError("Cannot save and delete a preset in the same request.")
        if "save_preset" in payload:
            name = _name(payload["save_preset"])
            data["presets"][name] = dict(data["options"])
            data["selected"] = name
        elif "delete_preset" in payload:
            name = _name(payload["delete_preset"])
            if name not in data["presets"]:
                raise ValueError(f"Preset not found: {name}")
            del data["presets"][name]
            data["selected"] = ""
        else:
            selected = payload.get("selected", data["selected"])
            if not isinstance(selected, str):
                raise ValueError("Selected preset must be text.")
            data["selected"] = selected if data["presets"].get(selected) == data["options"] else ""
        _write(settings, data)
        return data


def save_preset(name: str, options: ConversionOptions) -> dict:
    # CLI operations change the named collection without changing the desktop's
    # current options, selection, or destination.
    name = _name(name)
    with _locked_settings() as settings:
        data = _decode(settings)
        data["presets"][name] = ConversionOptions.from_dict(options.to_dict()).to_dict()
        if data["selected"] == name and data["options"] != data["presets"][name]:
            data["selected"] = ""
        _write(settings, data)
        return data


def delete_preset(name: str) -> dict:
    with _locked_settings() as settings:
        data = _decode(settings)
        name = _name(name)
        if name not in data["presets"]:
            raise ValueError(f"Preset not found: {name}")
        del data["presets"][name]
        if data["selected"] == name:
            data["selected"] = ""
        _write(settings, data)
        return data
