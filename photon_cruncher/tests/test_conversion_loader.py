from pathlib import Path
import tempfile
import unittest

import numpy as np

from photon_cruncher.conversion.recordings import write_recording
from photon_cruncher.io.loader import load_session


class ConvertedLoaderTests(unittest.TestCase):
    def test_mat_and_h5_preserve_timing_and_analysis_epocs(self):
        source = {
            "streams": {"x405A": {"fs": 100.0, "start_time": 3.5, "data": np.arange(60.0)},
                        "x465A": {"fs": 100.0, "start_time": 3.5, "data": np.arange(60.0)}},
            "epocs": {"CL1_": {"onset": np.array([5.0, 6.0]), "offset": np.array([5.5, 6.5]), "data": np.array([1, 2])},
                      "Cam1": {"onset": np.array([1.0])}},
            "info": {"name": "synthetic"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            for fmt in ("mat", "h5"):
                with self.subTest(format=fmt):
                    path = Path(tmp) / f"source.{fmt}"
                    write_recording(path, source, fmt)
                    result = load_session(path)
                    self.assertEqual(result.streams["x465A"].t0, 3.5)
                    np.testing.assert_array_equal(result.streams["x465A"].data, np.arange(60.0))
                    np.testing.assert_array_equal(result.epocs["CL1_"].values, [1, 2])
                    self.assertNotIn("Cam1", result.epocs)

    def test_multichannel_photometry_is_rejected(self):
        data = {"streams": {"x465A": {"fs": 100, "data": np.ones((2, 20))}}, "epocs": {}}
        with tempfile.TemporaryDirectory() as tmp:
            for fmt in ("mat", "h5"):
                path = Path(tmp) / f"multi.{fmt}"
                write_recording(path, data, fmt)
                with self.assertRaisesRegex(ValueError, "x465A.*multichannel"):
                    load_session(path)

    def test_unrelated_multichannel_stream_is_reported(self):
        data = {"streams": {"Fi1d": {"fs": 10, "data": np.ones((2, 20))}}, "epocs": {}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "multi.h5"
            write_recording(path, data, "h5")
            self.assertEqual(load_session(path).info["analysis_omitted_multichannel_streams"], ["Fi1d"])
