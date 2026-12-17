from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings
from scipy.io import savemat

from photon_cruncher import cli
from photon_cruncher.conversion import preferences
from photon_cruncher.conversion.recordings import read_recording


class ConversionCliTests(unittest.TestCase):
    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, json.loads(out.getvalue() or err.getvalue())

    def test_presets_overrides_and_conversion_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = QSettings(str(root / "settings.ini"), QSettings.Format.IniFormat)
            with patch.object(preferences, "_settings", return_value=settings):
                code, _ = self.invoke("convert", "--save-preset", "My preset", "--format", "h5")
                self.assertEqual(code, 0)
                self.assertIn("My preset", self.invoke("convert", "--list-presets")[1]["presets"])
                source = root / "test.mat"
                savemat(source, {"data": {"streams": {"x465A": {"fs": 10, "data": [1, 2, 3]}},
                                          "epocs": {"Cue": {"onset": [0.1], "offset": [0.2]}}}})
                code, report = self.invoke("convert", str(source), "--output-dir", str(root / "out"),
                                           "--preset", "My preset", "--format", "mat")
                self.assertEqual(code, 0, report)
                self.assertEqual(Path(report["converted"][0]["path"]).suffix, ".mat")
                self.assertEqual(self.invoke("convert", "--delete-preset", "My preset")[0], 0)
                self.assertNotIn("My preset", self.invoke("convert", "--list-presets")[1]["presets"])

    def test_rejects_summary_that_would_overwrite_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.mat"
            source.write_bytes(b"original")
            code, report = self.invoke("convert", str(source), "--output-dir", str(root / "out"),
                                       "--summary-json", str(source))
            self.assertEqual(code, cli.EXIT_INVALID, report)
            self.assertEqual(source.read_bytes(), b"original")

    def test_channel_selection_and_both_ttl_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "single.mat"
            savemat(source, {"data": {
                "streams": {f"x465{key}": {"fs": 10, "data": [1, 2]} for key in "ABC"},
                "epocs": {key: {"onset": [i]} for i, key in enumerate(
                    ("St1_", "IL1_", "CL1_", "St2_", "IL2_", "CL2_"), 1)},
            }})
            code, result = self.invoke(
                "convert", str(source), "--output-dir", str(root / "out"),
                "--no-streams-b", "--no-streams-c", "--sa-ttl-side", "both",
                "--infusion", "prl-to-sa",
            )
            self.assertEqual(code, 0, result)
            recording = read_recording(result["converted"][0]["path"])
            self.assertEqual(set(recording["streams"]), {"x465A"})
            self.assertEqual(recording["epocs"]["aRw_"]["onset"], 1)
            self.assertEqual(recording["epocs"]["bRw_"]["onset"], 4)

    def test_invalid_run_options_and_existing_summary_are_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = root / "report.json"
            report.write_text("unchanged")
            code, _ = self.invoke("convert", "--list-presets", "--summary-json", str(report))
            self.assertEqual(code, cli.EXIT_INVALID)
            self.assertEqual(report.read_text(), "unchanged")
            code, data = self.invoke("convert", "missing", "--output-dir", str(root / "out"),
                                     "--no-streams", "--no-epocs")
            self.assertEqual(code, cli.EXIT_INVALID, data)
            self.assertFalse((root / "out").exists())

    def test_hdf5_folder_discovery_is_case_insensitive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a.H5", "b.hdf5", "c.MAT"):
                (root / name).touch()
            self.assertEqual({p.name for p in cli.discover_input_paths([root])},
                             {"a.H5", "b.hdf5", "c.MAT"})


if __name__ == "__main__":
    unittest.main()
