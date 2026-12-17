"""Native settings-backed conversion preferences."""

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
