"""End-to-end conversion safety and scientific equivalence on synthetic data."""

import errno
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import loadmat

from photon_cruncher.conversion import ConversionOptions, convert_sources
from photon_cruncher.conversion.recordings import read_recording, write_recording
from photon_cruncher.conversion import runner


def _epoc(*times):
    return {"onset": np.array(times), "offset": np.array(times) + 0.5}


def _paired():
    return {
        "streams": {
            key: {"data": np.arange(20, dtype=np.float32), "fs": 10}
            for key in ("x405A", "x465A", "x405C", "x560C", "Fi1r", "Fi2d", "Aux")
        },
        "epocs": {
            "St1_": _epoc(0, 10), "CL1_": _epoc(1, 12), "IL1_": _epoc(15),
            "Pe1_": _epoc(3, 13), "St2_": _epoc(20), "CL2_": _epoc(22),
            "IL2_": _epoc(27), "Cam1": _epoc(5), "Tick": _epoc(6),
        },
    }


class ConversionRunnerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "001_PRL_test_002_PRL_vehicle.mat"
        self.out = self.root / "out"
        write_recording(self.source, _paired(), "mat")

    def test_stream_group_filters_combine_with_manual_exclusions_and_keep_both_ttls(self):
        data = _paired()
        for name in ("x405B", "x465B", "x560B", "x590B", "AuxC"):
            data["streams"][name] = data["streams"]["x405A"]
        write_recording(self.source, data, "mat")
        for fmt in ("h5", "mat"):
            options = ConversionOptions(
                format=fmt, streams_b=False, streams_c=False, exclude_streams=("Aux",),
                exclude_epocs=("IL2_",), infusion="prl-to-sa", sa_ttl_side="both",
            )
            report = convert_sources(self.source, self.out, options)
            self.assertEqual(len(report["converted"]), 1, report)
            output = read_recording(report["converted"][0]["path"])
            self.assertEqual(set(output["streams"]), {"x405A", "x465A", "AuxC"})
            self.assertNotIn("IL2_", output["epocs"])
            for key, value in (("aRL_", 15), ("bRL_", 27)):
                np.testing.assert_equal(np.ravel(output["epocs"][key]["onset"]), [value])
            removed = json.loads(output["photonConversion"])["removed"]["streams"]
            self.assertTrue({"x405B", "x590B", "x560C", "Aux"}.issubset(removed))

    def test_keep_only_c_uses_c_for_prl_classification(self):
        options = ConversionOptions(streams_a=False, streams_b=False, infusion="prl")
        report = convert_sources(self.source, self.out, options)
        output = read_recording(report["converted"][0]["path"])
        self.assertEqual(set(output["streams"]), {"x405C", "x560C", "Aux"})
        self.assertIn("cNoRewC", output["epocs"])
        self.assertNotIn("cNoRewA", output["epocs"])

    def test_split_self_administration_separates_a_and_b(self):
        options = ConversionOptions(split=True, infusion="prl-to-sa", swap_on_off=True)
        report = convert_sources(self.source, self.out, options)
        self.assertEqual([r["side"] for r in report["converted"]], ["A", "C"])
        a, c = (read_recording(r["path"])["epocs"] for r in report["converted"])
        self.assertNotIn("bRw_", a)
        self.assertNotIn("aRw_", c)
        np.testing.assert_equal(np.ravel(a["aRL_"]["onset"]), [15.5])
        np.testing.assert_equal(np.ravel(c["bRL_"]["onset"]), [27.5])

    def test_one_read_split_derive_swap_filter_then_round_trip(self):
        original = self.source.read_bytes()
        options = ConversionOptions(
            split=True, infusion="prl", swap_on_off=True, format="h5",
            exclude_streams=("Aux",), exclude_epocs=("Pe1_",), remove_cameras=True,
            remove_tick=True,
        )
        with patch.object(runner, "read_recording", wraps=read_recording) as reader:
            report = convert_sources([self.root, self.source], self.out, options)
            reader.assert_called_once()
        self.assertEqual(report["errors"], [])
        self.assertEqual([r["side"] for r in report["converted"]], ["A", "C"])
        a, c = (read_recording(r["path"]) for r in report["converted"])
        self.assertEqual(set(a["streams"]), {"x405A", "x465A"})
        self.assertEqual(set(c["streams"]), {"x405C", "x560C"})
        self.assertFalse(set(a["epocs"]) & {"Pe1_", "St2_", "Cam1", "Tick", "cRewC"})
        np.testing.assert_array_equal(a["epocs"]["cRewA"]["onset"], [1, 12])
        np.testing.assert_array_equal(a["epocs"]["CL1_"]["onset"], [1.5, 12.5])
        np.testing.assert_array_equal(a["epocs"]["cueCorA"]["onset"], [0, 10])
        np.testing.assert_array_equal(c["epocs"]["cNoRewC"]["onset"], [22])
        self.assertIn("No pellet", report["converted"][1]["warnings"][0])
        self.assertEqual(self.source.read_bytes(), original)
        report = convert_sources(self.out, self.root / "final", ConversionOptions())
        self.assertEqual(len(report["converted"]), 2)
        mat = self.root / "final" / "001_PRL_test.mat"
        meta = json.loads(read_recording(mat)["photonConversion"])["previous"]
        self.assertEqual(meta["source"], str(self.source))
        self.assertEqual(meta["options"], options.to_dict())
        self.assertIn("x560C", meta["removed"]["streams"])
        data = loadmat(mat, struct_as_record=False)["data"][0, 0]
        self.assertEqual(data.streams[0, 0].x405A[0, 0].data.shape, (1, 20))
        self.assertEqual(data.epocs[0, 0].cRewA[0, 0].onset.shape, (2, 1))

    def test_duplicates_are_isolated_and_existing_files_skip_before_load(self):
        other = self.root / "second" / self.source.name
        other.parent.mkdir()
        write_recording(other, _paired(), "mat")
        options = ConversionOptions(split=True)
        result = convert_sources(self.root, self.out, options)
        paths = [Path(r["path"]) for r in result["converted"]]
        self.assertEqual(len(set(paths)), 4)
        self.assertTrue(all(p.is_file() for p in paths))
        paths[0].write_bytes(b"preserve")
        with patch.object(runner, "read_recording") as reader:
            again = convert_sources(self.root, self.out, options)
            reader.assert_not_called()
        self.assertEqual(len(again["skipped"]), 4)
        self.assertEqual(paths[0].read_bytes(), b"preserve")

    def test_tank_discovery_skips_hidden_and_prefers_raw_blocks(self):
        block = self.root / "tank" / "Block.1"
        block.mkdir(parents=True)
        (block / "block.tsq").touch()
        hidden = self.root / ".old"
        hidden.mkdir()
        (hidden / "block.tsq").touch()
        with patch.object(runner, "read_recording", return_value=_paired()) as reader:
            report = convert_sources([self.root, block], self.out, ConversionOptions())
        self.assertEqual(reader.call_args.args[0], block)
        self.assertEqual(len(report["converted"]), 1)
        self.assertTrue((self.out / "Block.1.mat").exists())
        self.assertTrue(convert_sources(block, block / "out", ConversionOptions())["errors"])
        self.assertFalse((block / "out").exists())

    def test_bad_file_and_ambiguous_ttls_do_not_stop_other_inputs(self):
        bad = self.root / "broken.mat"
        bad.write_bytes(b"invalid")
        second = self.root / "single.mat"
        data = _paired()
        del data["epocs"]["St2_"]
        write_recording(second, data, "mat")
        report = convert_sources([bad, self.source, second], self.out, ConversionOptions(infusion="prl"))
        self.assertEqual(report["errors"][0]["source"], str(bad))
        self.assertIn("Both PRL", report["skipped"][0]["reason"])
        self.assertEqual(report["converted"][0]["source"], str(second))
        self.assertIn("cueCorA", read_recording(self.out / second.name)["epocs"])
        self.assertFalse((self.out / self.source.name).exists())

    def test_cancel_during_write_leaves_no_partial_output(self):
        cancel = threading.Event()

        def write_and_cancel(*args):
            write_recording(*args)
            cancel.set()

        with patch.object(runner, "write_recording", side_effect=write_and_cancel):
            result = convert_sources(self.source, self.out, ConversionOptions(split=True),
                                     cancel_requested=cancel.is_set)
        self.assertTrue(result["cancelled"])
        self.assertFalse(result["converted"])
        self.assertEqual(list(self.out.iterdir()), [])

    def test_external_drives_and_publication_races_preserve_existing_files(self):
        target = self.out / self.source.name

        def race(staged, destination):
            destination.write_bytes(b"someone else's recording")
            raise OSError(errno.EPERM, "no hard links")

        with patch.object(runner.os, "link", side_effect=race):
            result = convert_sources(self.source, self.out, ConversionOptions())
        self.assertEqual(len(result["skipped"]), 1)
        self.assertEqual(target.read_bytes(), b"someone else's recording")
        with patch.object(runner.os, "link", side_effect=OSError(errno.EPERM, "no hard links")):
            result = convert_sources(self.source, self.out, ConversionOptions(format="h5"))
        self.assertEqual(len(result["converted"]), 1)

    def test_empty_outputs_and_incompatible_settings_are_rejected(self):
        for settings in (dict(streams=False, epocs=False), dict(epocs=False, swap_on_off=True),
                         dict(split=True, infusion="prl", task="vto"), dict(sa_ttl_side="C")):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                convert_sources(self.source, self.out, ConversionOptions(**settings))
        result = convert_sources(self.source, self.out, ConversionOptions(streams=False, epocs=False, snips=True))
        self.assertIn("No stores", result["errors"][0]["reason"])
        self.assertFalse(result["converted"])
