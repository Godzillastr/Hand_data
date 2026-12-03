"""Read-only replay selection, clock control and synchronized figure tests."""

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
from modules.visualization import replay


def record(stamp, adc, markers=None):
    return {
        "glove": {"received_monotonic_ns": stamp, "data": {"adc": adc}},
        "matched": markers is not None,
        "delta_ms": 2.5 if markers is not None else None,
        "mocap": {"data": {"frame_number": 42, "markers": markers}} if markers is not None else None,
    }


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.records = [
            record(10_000_000_000, list(range(45)), [{"id": 7, "name": "球7", "x": 1, "y": 2, "z": 3}]),
            record(10_100_000_000, [100] * 45),
            record(10_300_000_000, [200] * 45, [
                {"id": 7, "x": -1, "y": 4, "z": 2},
                {"id": 42, "x": 5, "y": 6, "z": 7},
            ]),
        ]
        self.path = self.write(self.root / "session", self.records)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, directory, records):
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "paired.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
        (directory / "metadata.json").write_text(json.dumps({"coordinate_unit": "mm", "up_axis": "Y", "mode": "live"}))
        return directory

    def test_exact_values_timing_groups_and_missing_marker_frame(self):
        data = replay.load_recording(self.path)
        np.testing.assert_allclose(data.times, [0, 0.1, 0.3])
        np.testing.assert_array_equal(data.frames[0].adc, list(range(45)))
        np.testing.assert_array_equal(data.means[0], [4, 13, 22, 31, 40])
        self.assertEqual(data.frames[0].markers[0]["id"], 7)
        self.assertEqual(data.frames[0].markers[0]["name"], "球7")
        self.assertEqual(data.frames[1].markers, ())
        self.assertEqual(data.frames[2].markers[0]["x"], -1)
        self.assertEqual(data.metadata["coordinate_unit"], "mm")
        for t, expected in ((-1, 0), (0.099, 0), (0.1, 1), (0.299, 1), (100, 2)):
            self.assertEqual(data.index_at(t), expected)

    def test_latest_session_skips_empty_recordings(self):
        self.write(self.root / "20260101_010101", self.records)
        newest = self.write(self.root / "20260102_010101", self.records)
        self.write(self.root / "20260103_010101", [])
        self.assertEqual(replay.find_latest_session(self.root), newest)

    def test_rejects_bad_adc_nonfinite_xyz_duplicate_ids_and_backwards_time(self):
        bad_adc = record(1, [0] * 44)
        bad_xyz = record(1, [0] * 45, [{"id": 7, "x": float("nan"), "y": 0, "z": 0}])
        duplicate = record(1, [0] * 45, [{"id": 7, "x": 0, "y": 0, "z": 0}] * 2)
        bad_mocap = record(1, [0] * 45, [])
        bad_mocap["mocap"] = {}
        for rows in ([bad_adc], [bad_xyz], [duplicate], [bad_mocap], [self.records[1], self.records[0]]):
            with self.subTest(rows=rows):
                self.write(self.path, rows)
                with self.assertRaisesRegex(ValueError, "行"):
                    replay.load_recording(self.path)

    def test_clock_pause_rate_seek_end_and_duplicate_time_steps(self):
        data = replay.load_recording(self.path)
        clock = replay.Playback(data, speed=1, now=0)
        clock.play(now=0)
        clock.tick(now=0.08)
        self.assertAlmostEqual(clock.position, 0.08)
        clock.set_speed(2, now=0.08)
        clock.tick(now=0.13)
        self.assertAlmostEqual(clock.position, 0.18)
        self.assertEqual(clock.index, 1)
        clock.pause(now=0.13)
        clock.tick(now=5)
        self.assertAlmostEqual(clock.position, 0.18)
        clock.seek(0.1, now=5)
        self.assertEqual(clock.index, 1)
        clock.step(1, now=5)
        self.assertEqual(clock.index, 2)
        clock.play(now=6)
        self.assertEqual(clock.index, 0)
        clock.tick(now=7)
        self.assertEqual(clock.index, 2)
        self.assertFalse(clock.playing)

        self.records[1]["glove"]["received_monotonic_ns"] = 10_000_000_000
        self.write(self.path, self.records)
        clock = replay.Playback(replay.load_recording(self.path), now=0)
        clock.step(1, now=0)
        self.assertEqual(clock.index, 1)
        clock.step(-1, now=0)
        self.assertEqual(clock.index, 0)

    def test_two_figures_show_same_frame_and_clear_missing_points(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        data = replay.load_recording(self.path)
        windows = replay.ReplayWindows(plt, data)
        try:
            self.assertNotEqual(windows.mocap_figure.number, windows.tactile_figure.number)
            windows.clock.seek(0.3)
            windows.refresh()
            self.assertEqual(len(windows.scatter.get_offsets()), 2)
            np.testing.assert_array_equal(windows.images[0].get_array(), np.full((3, 3), 200))
            color = windows.colors[7]
            windows.clock.seek(0.1)
            windows.refresh()
            self.assertIsNone(windows.scatter)
            np.testing.assert_array_equal(windows.images[4].get_array(), np.full((3, 3), 100))
            windows.clock.seek(0)
            windows.refresh()
            self.assertEqual(windows.colors[7], color)
            np.testing.assert_array_equal(windows.images[1].get_array(), np.arange(9, 18).reshape(3, 3))
        finally:
            windows.close()
        self.assertFalse(plt.fignum_exists(windows.mocap_figure.number))
        self.assertFalse(plt.fignum_exists(windows.tactile_figure.number))


if __name__ == "__main__":
    unittest.main()
