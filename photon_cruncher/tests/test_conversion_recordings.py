import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import h5py
import numpy as np

from photon_cruncher.conversion.recordings import read_h5, read_recording, write_recording


class ConversionRecordingTests(unittest.TestCase):
    def setUp(self):
        self.data = {
            "info": {"name": "synthetic", "timestamp": "2026-01-02"},
            "streams": {"x465A": {"data": np.arange(12, dtype=np.float32).reshape(2, 6), "fs": 10.0, "start_time": 3.0}},
            "epocs": {"Cam1": {"onset": np.array([2., 4.]), "offset": np.array([3., 5.]), "data": np.array([7., 8.])},
                      "Tick": {"onset": np.array([1., 2.])}},
        }

    def test_mat_and_h5_preserve_events_and_multichannel_streams(self):
        with tempfile.TemporaryDirectory() as tmp:
            for fmt in ("mat", "h5"):
                with self.subTest(fmt=fmt):
                    path = Path(tmp) / f"out.{fmt}"
                    write_recording(path, self.data, fmt)
                    result = read_recording(path)
                    np.testing.assert_array_equal(result["streams"]["x465A"]["data"], self.data["streams"]["x465A"]["data"])
                    self.assertEqual(float(result["streams"]["x465A"]["start_time"]), 3)
                    np.testing.assert_array_equal(result["epocs"]["Cam1"]["offset"], [3, 5])
                    self.assertIn("Tick", result["epocs"])
                    self.assertNotIn("streams", read_recording(path, streams=False))

    def test_hdf_unicode_and_binary_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.h5"
            write_recording(path, {"info": {"unicode": "μ", "binary": b"\xff"}}, "h5")
            result = read_h5(path)
            self.assertEqual(result["info"]["unicode"], "μ")
            self.assertEqual(result["info"]["binary"], b"\xff")
            with h5py.File(path) as h:
                self.assertEqual(h.attrs["schema"], "photon-cruncher-recording-v1")

    def test_tdt_categories_and_normalization(self):
        import tdt
        raw = {"streams": {"_465A": {"fs": 10, "data": np.arange(3)}},
               "epocs": {"Tick": {"onset": np.array([1])}}, "info": {"blockname": "block"}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(tdt, "read_block", return_value=raw) as read:
            result = read_recording(Path(tmp), snips=True)
            self.assertIn("x465A", result["streams"])
            self.assertIn("Tick", result["epocs"])
            self.assertEqual(set(read.call_args.kwargs["evtype"]), {"streams", "epocs", "snips"})

    def test_rejects_invalid_mat_fields_and_values_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            for data, field in (({"epocs": {"_bad": {}}}, "_bad"),
                                ({"info": {"bad": None}}, "info.bad"),
                                ({"info": {"x" * 64: 1}}, "x" * 64)):
                path = Path(tmp) / "out.mat"
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                    write_recording(path, data, "mat")
                self.assertFalse(path.exists())

    def test_tdt_digit_prefixed_stores_normalize_in_all_categories(self):
        import tdt
        raw = {"epocs": {"_123_": {"onset": np.array([1., 2.])}},
               "scalars": {"_123i": {"data": np.array([3.])}}, "info": {}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(tdt, "read_block", return_value=raw):
            result = read_recording(Path(tmp), scalars=True)
            self.assertIn("x123_", result["epocs"])
            self.assertIn("x123i", result["scalars"])
            path = Path(tmp) / "recording.mat"
            write_recording(path, result, "mat")
            loaded = read_recording(path, scalars=True)
            np.testing.assert_array_equal(loaded["epocs"]["x123_"]["onset"], [1., 2.])
            self.assertIn("x123i", loaded["scalars"])

    def test_colliding_normalized_tdt_store_names_fail(self):
        import tdt
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            tdt, "read_block", return_value={"epocs": {"_123_": {}, "x123_": {}}}
        ):
            with self.assertRaisesRegex(ValueError, "Duplicate normalized epocs"):
                read_recording(Path(tmp))

    def test_rejects_unknown_hdf5(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "external.h5"
            with h5py.File(path, "w") as f:
                f.create_group("data")
            with self.assertRaisesRegex(ValueError, "schema"):
                read_h5(path)
