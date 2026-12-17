"""Native settings-backed conversion preferences."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings

from photon_cruncher.conversion.options import ConversionOptions
from photon_cruncher.conversion import preferences


class ConversionPreferencesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "app.ini")
        self.patch = patch.object(preferences, "_settings", side_effect=lambda: QSettings(
            self.path, QSettings.Format.IniFormat
        ))
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_named_presets_persist_and_edits_become_custom(self):
        defaults = preferences.load_preferences()["options"]
        saved = preferences.save_preferences({
            "options": {**defaults, "format": "h5"},
            "selected": "", "output_dir": "/exports", "save_preset": "Experiment"
        })
        self.assertEqual(saved["selected"], "Experiment")
        self.assertEqual(preferences.load_preferences()["presets"]["Experiment"]["format"], "h5")
        edited = preferences.save_preferences({
            "options": {**saved["options"], "format": "mat"},
            "selected": "Experiment", "output_dir": "/exports"
        })
        self.assertEqual(edited["selected"], "")
        self.assertEqual(edited["presets"]["Experiment"]["format"], "h5")
        self.assertEqual(edited["output_dir"], "/exports")

    def test_cli_mutations_preserve_active_options_and_other_presets(self):
        options = ConversionOptions.from_dict({"format": "h5"})
        preferences.save_preset("One", options)
        preferences.save_preset("Two", ConversionOptions.from_dict({"format": "mat"}))
        preferences.delete_preset("One")
        state = preferences.load_preferences()
        self.assertEqual(list(state["presets"]), ["Two"])
        with self.assertRaises(ValueError):
            preferences.delete_preset("One")

    def test_old_presets_and_active_controls_survive_removal_of_event_creators(self):
        settings = QSettings(self.path, QSettings.Format.IniFormat)
        legacy = {"infusion": "wd", "timestamps_dir": "old", "format": "h5"}
        settings.setValue("conversion/preferences_v1", json.dumps({
            "options": legacy, "selected": "Older", "output_dir": "Exports",
            "presets": {"Older": legacy, "Other": {"infusion": "wheel"},
                        "Current": {"infusion": "prl", "timestamps_dir": ""}},
        }))
        settings.sync()
        state = preferences.load_preferences()
        self.assertEqual(state["options"]["format"], "h5")
        self.assertEqual(state["options"]["infusion"], "none")
        self.assertEqual(state["presets"]["Other"]["infusion"], "none")
        self.assertEqual(state["presets"]["Current"]["infusion"], "prl")
        self.assertEqual(state["selected"], "Older")
        self.assertNotIn("timestamps_dir", state["options"])
        self.assertTrue(all(state["options"][f"streams_{group}"] for group in "abc"))
        preferences.save_preferences({"save_preset": "A only", "options": {
            "streams_b": False, "streams_c": False, "infusion": "prl-to-sa", "sa_ttl_side": "both",
        }})
        restored = preferences.load_preferences()
        self.assertEqual(restored["options"], restored["presets"]["A only"])
        self.assertFalse(restored["options"]["streams_b"])
        self.assertFalse(restored["options"]["streams_c"])
        self.assertEqual(restored["options"]["sa_ttl_side"], "both")
        self.assertEqual(restored["output_dir"], "Exports")

    def test_invalid_names_and_corruption_are_not_silently_replaced(self):
        for name in ("", "Custom", "newline\nname"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                preferences.save_preset(name, ConversionOptions.from_dict({}))
        settings = QSettings(self.path, QSettings.Format.IniFormat)
        settings.setValue("conversion/preferences_v1", "{")
        settings.sync()
        with self.assertRaisesRegex(ValueError, "Cannot read saved"):
            preferences.load_preferences()
        self.assertEqual(settings.value("conversion/preferences_v1"), "{")


if __name__ == "__main__":
    unittest.main()
