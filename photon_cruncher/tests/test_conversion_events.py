import tempfile
import unittest
from pathlib import Path

import numpy as np
from photon_cruncher.conversion.events import MissingEvents, transform_events


def apply(data, infusion, **overrides):
    settings = dict(swap_on_off=False, side=None, dual_fiber=False, name="mouse", timestamps_dir=None)
    settings.update(overrides)
    return transform_events(data, infusion=infusion, **settings)


def ev(*values):
    return {"onset": np.array(values), "offset": np.array(values) + 0.5}


class EventConversionTests(unittest.TestCase):
    def test_prl_reward_window_and_preceding_cue(self):
        data = {"streams": {"x405A": {}}, "epocs": {"St1_": ev(1, 10), "CL1_": ev(2, 11), "IL1_": ev(5), "Pe1_": ev(4, 13.01)}}
        apply(data, "prl")
        e = data["epocs"]
        np.testing.assert_array_equal(e["cRewA"]["onset"], [2])
        np.testing.assert_array_equal(e["cNoRewA"]["onset"], [11])
        np.testing.assert_array_equal(e["iNoRewA"]["onset"], [5])
        np.testing.assert_array_equal(e["cueCorA"]["onset"], [1, 10])
        np.testing.assert_array_equal(e["levers"]["onset"], [2, 5, 11])

    def test_rejects_ambiguous_prl_and_existing_epoc(self):
        with self.assertRaises(MissingEvents):
            apply({"streams": {"x405A": {}, "x405C": {}}, "epocs": {}}, "prl")
        data = {"streams": {"x405A": {}}, "epocs": {"St1_": ev(1), "levers": ev(1)}}
        with self.assertRaises(MissingEvents):
            apply(data, "prl")

    def test_dual_fiber_ttl_side_and_prl_to_sa(self):
        data = {"streams": {"x405C": {}}, "epocs": {
            "St2_": ev(1, 4), "CL2_": ev(2), "IL2_": ev(5), "Pe2_": ev(6)
        }}
        apply(data, "prl", dual_fiber=True)
        np.testing.assert_array_equal(data["epocs"]["cNoRewC"]["onset"], [2])
        np.testing.assert_array_equal(data["epocs"]["iRewC"]["onset"], [5])
        data = {"epocs": {"St1_": ev(1), "IL1_": ev(2), "CL1_": ev(3)}}
        apply(data, "prl-to-sa")
        np.testing.assert_array_equal(data["epocs"]["aLL_"]["onset"], [3])
        self.assertIsNot(data["epocs"]["aLL_"], data["epocs"]["CL1_"])

    def test_wheel_and_cup(self):
        data = {"epocs": {"Cam1": {"notes": {"index": [1, 4], "ts": [3, 4]}}}}
        apply(data, "wheel")
        np.testing.assert_allclose(data["epocs"]["runStop"]["offset"], [4.01])
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            (p / "mouse_leftCup.csv").write_text("LeftStart,LeftStop\n1,2\n")
            (p / "mouse_rightCup.csv").write_text("RightStart,RightStop\n3,4\n")
            apply(data, "wd", timestamps_dir=p)
            np.testing.assert_array_equal(data["epocs"]["rApp"]["onset"], [3])

    def test_swap_preserves_original_reference_and_errors_on_missing(self):
        original = ev(1)
        data = {"epocs": {"St1_": ev(2), "IL1_": original}}
        apply(data, "none", swap_on_off=True)
        np.testing.assert_array_equal(data["epocs"]["IL1_"]["onset"], [1.5])
        np.testing.assert_array_equal(original["onset"], [1])
        with self.assertRaises(MissingEvents):
            apply({"epocs": {"IL1_": ev(1)}}, "none", swap_on_off=True)

    def test_offset_substitution_requires_finite_matching_timestamps(self):
        for offsets in ([1], [2, np.inf]):
            data = {"epocs": {"St1_": ev(1), "IL1_": {"onset": [1, 2], "offset": offsets}}}
            with self.subTest(offsets=offsets), self.assertRaisesRegex(MissingEvents, "finite offset"):
                apply(data, "none", swap_on_off=True)

    def test_explicit_side_in_two_active_fibers_uses_only_its_own_events(self):
        data = {"streams": {"x405A": {}, "x405C": {}}, "epocs": {
            "St1_": ev(1), "CL1_": ev(2), "Pe1_": ev(5),
            "St2_": ev(3), "CL2_": ev(4), "IL2_": ev(6), "Pe2_": ev(6),
        }}
        apply(data, "prl", side="C")
        np.testing.assert_array_equal(data["epocs"]["levers"]["onset"], [4, 6])
        np.testing.assert_array_equal(data["epocs"]["iRewC"]["data"], [3])
        np.testing.assert_array_equal(data["epocs"]["cRewC"]["data"], [1])
        self.assertNotIn("cueCorA", data["epocs"])
