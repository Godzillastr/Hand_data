"""Recorded FZMotion hand with omitted parent fields and local child poses."""
import copy
import json
from pathlib import Path
import unittest

import numpy as np


class RealHandTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads((Path(__file__).parent / "fixtures/fzmotion_hand_missing_parents.json").read_text())

    def test_recorded_hand_is_aligned_to_observed_markers_without_editing_raw_data(self):
        from modules.mocap.geometry import skeleton_display, skeleton_world
        original = copy.deepcopy(self.fixture)
        hand, space, warnings = skeleton_display(self.fixture["skeleton"], "world", self.fixture["markers"])
        self.assertEqual(space, "local")
        self.assertEqual(hand["bones"][6]["parent_id"], 5)
        self.assertTrue(warnings)
        world = skeleton_world(hand, space)
        # Independent XYZ of actual named camera markers in the same packet.
        np.testing.assert_allclose(world[5][0], [263.7740173339844, 210.26731872558594, 319.1751708984375], atol=0.02)
        np.testing.assert_allclose(world[6][0], [240.9569854736328, 226.8928680419922, 284.949951171875], atol=0.02)
        np.testing.assert_allclose(world[18][0], [314.587646484375, 236.419921875, 279.0380554199219], atol=0.02)
        # Virtual/default-confidence nodes may be drawn only when a current
        # named camera marker independently verifies their resolved position.
        self.assertNotIn(17, world)  # unobserved structural joint is used for FK only
        self.assertTrue(hand["bones"][17]["transform_verified"])
        self.assertIn(8, world)
        self.assertNotIn(2, world)  # unobserved thumb, no confirming marker
        self.assertEqual(self.fixture, original)

    def test_mode_is_not_overridden_without_matching_observed_markers(self):
        from modules.mocap.geometry import skeleton_display
        hand, space, warnings = skeleton_display(self.fixture["skeleton"], "world", [])
        self.assertEqual(space, "world")
        self.assertEqual(hand["bones"][6]["parent_id"], 5)
        self.assertTrue(warnings)

    def test_four_matching_nodes_do_not_override_mode_when_most_observed_nodes_cannot_resolve(self):
        from modules.mocap.geometry import skeleton_display
        hand = copy.deepcopy(self.fixture["skeleton"])
        for identity in (1, 9, 13, 17):
            for key in ("qx", "qy", "qz", "qw"):
                hand["bones"][identity][key] = 0
        _, space, _ = skeleton_display(hand, "world", self.fixture["markers"])
        self.assertEqual(space, "world")

    def test_valid_sdk_hierarchy_and_unknown_layouts_are_left_unchanged(self):
        from modules.mocap.geometry import skeleton_display
        hand = copy.deepcopy(self.fixture["skeleton"])
        hand["bones"][6]["parent_id"] = 5
        result, space, warnings = skeleton_display(hand, "world", self.fixture["markers"])
        self.assertEqual(result, hand)
        self.assertEqual(space, "world")
        self.assertEqual(warnings, [])
        hand = copy.deepcopy(self.fixture["skeleton"])
        hand["bones"][5]["name"] = "UnrecognizedBone"
        result, space, warnings = skeleton_display(hand, "world", self.fixture["markers"])
        self.assertEqual(result, hand)
        self.assertEqual(space, "world")
        self.assertEqual(warnings, [])

    def test_actually_world_coordinates_are_not_mistaken_for_local_coordinates(self):
        from modules.mocap.geometry import skeleton_display
        hand = copy.deepcopy(self.fixture["skeleton"])
        markers = {m["name"]: m for m in self.fixture["markers"]}
        for identity, marker in ((5, "HandIndex"), (6, "IndexM1"), (7, "IndexM2"),
                                 (9, "HandMiddle"), (10, "MiddleM1"), (11, "MiddleM2")):
            point = markers["RightHandSys0" + marker]
            for axis in ("x", "y", "z"):
                hand["bones"][identity][axis] = point[axis]
        result, space, warnings = skeleton_display(hand, "world", self.fixture["markers"])
        self.assertEqual(space, "world")
        self.assertEqual(result["bones"][6]["x"], 240.9569854736328)

    def test_hiding_scatter_keeps_verified_hand_and_excludes_scatter_from_viewport(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from modules.common.recordings import ReplayFrame, Recording
        from modules.mocap.geometry import recording_limits
        from modules.visualization.replay import ReplayWindows
        raw = copy.deepcopy(self.fixture)
        frame = ReplayFrame(None, tuple(raw["markers"]), True, None, 1,
                            custom_skeletons=(raw["skeleton"],))
        recording = Recording(Path("fixture/mocap_raw.jsonl"), {"skeleton_space": "world", "up_axis": "Y"},
                              [frame], np.array([0.]), np.empty((1, 0)), recording_limits([frame], "world"))
        windows = ReplayWindows(plt, recording, view="mocap", hide_markers=True)
        try:
            self.assertIsNone(windows.scatter)
            self.assertGreater(len(windows.axes3d.lines), 8)
            self.assertGreater(windows.axes3d.get_ylim()[0], 100)
            self.assertIn("散点已隐藏", windows.mocap_status.get_text())
            self.assertEqual(self.fixture, raw)
            # Markers still support local/world evidence even while invisible.
            self.assertIn("local", " ".join(windows.asset_warnings))
        finally:
            windows.close()


if __name__ == "__main__":
    unittest.main()
