"""Synthetic two-animal naming and side isolation tests."""

import unittest

import numpy as np

from photon_cruncher.conversion.split import plan_split, split_recording


class ConversionSplitTests(unittest.TestCase):
    def test_matlab_filename_conventions(self):
        self.assertEqual(
            plan_split("001_PRL_VEH_002_PRL_DRUG.mat", "prl"),
            [("A", "001_PRL_VEH"), ("C", "002_PRL_DRUG")],
        )
        self.assertEqual(plan_split("001_SA_VEH_Empty_NA_NA", "self-admin"), [("A", "001_SA_VEH")])
        self.assertEqual(plan_split("001_VTO_002_VTO.h5", "vto"), [("A", "001_VTO"), ("C", "002_VTO")])

    def test_invalid_and_ambiguous_names_are_rejected(self):
        for name, task in [
            ("bad", "prl"),
            ("001__T_002_B_T", "prl"),
            ("Empty_NA_NA_Empty_NA_NA", "prl"),
            ("001_PRL_X_001_PRL_X", "prl"),
            ("../001_PRL_X_002_PRL_X", "prl"),
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                plan_split(name, task)

    def test_split_isolates_streams_epocs_and_preserves_input(self):
        values = np.array([1., 2.])
        data = {
            "streams": {key: {"data": values} for key in ("x405A", "x465A", "x560A", "x405C", "x465C", "x560C")},
            "epocs": {key: {"onset": values} for key in ("St1_", "CL1_", "Pe1_", "St2_", "CL2_", "Pe2_", "cRewA", "cRewC", "shared")},
            "info": {"nested": {"field": "original"}},
        }
        first = split_recording(data, "A", "prl", False)
        second = split_recording(data, "C", "prl", False)
        self.assertEqual(set(first["streams"]), {"x405A", "x465A", "x560A"})
        self.assertEqual(set(second["streams"]), {"x405C", "x465C", "x560C"})
        self.assertNotIn("St2_", first["epocs"])
        self.assertNotIn("cRewC", first["epocs"])
        self.assertNotIn("St1_", second["epocs"])
        self.assertIs(first["streams"]["x405A"]["data"], values)
        first["info"]["nested"]["field"] = "changed"
        self.assertEqual(data["info"]["nested"]["field"], "original")
        self.assertEqual(len(data["streams"]), 6)

    def test_dual_fiber_keeps_streams_and_removes_opposite_ttls(self):
        data = {"streams": {"x405A": {}, "x405C": {}}, "epocs": {"Rw1_": {}, "Rw2_": {}, "St1_": {}, "St2_": {}}}
        result = split_recording(data, "C", "vto", True)
        self.assertEqual(set(result["streams"]), {"x405A", "x405C"})
        self.assertEqual(set(result["epocs"]), {"Rw2_", "St2_"})

    def test_ambiguous_preinfused_levers_fail_safely(self):
        with self.assertRaisesRegex(ValueError, "Split before PRL infusion"):
            split_recording({"streams": {}, "epocs": {"St1_": {}, "St2_": {}, "levers": {}}}, "A", "prl", False)

    def test_self_administration_side_and_missing_fiber(self):
        data = {"streams": {"x405C": {}, "x465C": {}}, "epocs": {
            name: {} for name in ("aRL_", "aRw_", "aHL_", "aLL_", "bRL_", "bRw_", "IL1_")
        }}
        result = split_recording(data, "C", "self-admin", False)
        self.assertEqual(set(result["epocs"]), {"bRL_", "bRw_"})
        with self.assertRaisesRegex(ValueError, "No photometry streams for side A"):
            split_recording(data, "A", "self-admin", False)


if __name__ == "__main__":
    unittest.main()
