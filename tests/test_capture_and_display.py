"""Capture separation and genuinely offline recordings/plots."""

import argparse
import asyncio
import importlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class CaptureTests(unittest.TestCase):
    def test_mocap_only_never_starts_bluetooth(self):
        capture = importlib.import_module("modules.common.capture")
        args = argparse.Namespace(demo=False, mocap_only=True, glove_only=False,
            coordinate_unit="unknown", up_axis="unknown", max_delta_ms=30,
            print_hz=1, data_timeout=5, duration=0.02)

        async def mocap(receiver):
            receiver.emit(capture.make_sample("mocap", 1, {"frame_number": 1,
                "markers": [{"id": 7, "x": 1, "y": 2, "z": 3}]}))

        async def forbidden(receiver):
            raise AssertionError("动捕单独录制不应连接蓝牙")

        with tempfile.TemporaryDirectory() as temp:
            recorder = capture.Recorder(Path(temp) / "session", args)
            with patch.object(capture.Capture, "glove", forbidden), patch.object(capture.Capture, "mocap", mocap):
                asyncio.run(capture.run(args, recorder))
            self.assertEqual(recorder.counts["mocap"], 1)
            self.assertEqual(recorder.counts["glove"], 0)
            self.assertTrue(recorder.metadata["capture_ok"])

    def test_glove_only_records_every_frame_without_starting_mocap(self):
        capture = importlib.import_module("modules.common.capture")
        args = argparse.Namespace(demo=False, mocap_only=False, glove_only=True,
            coordinate_unit="unknown", up_axis="unknown", max_delta_ms=30,
            print_hz=1, data_timeout=5, duration=0.02)

        async def glove(receiver):
            receiver.emit(capture.make_sample("glove", 1, {"adc": [12] * 45}))
            receiver.emit(capture.make_sample("glove", 2, {"adc": [14] * 45}))

        async def forbidden(receiver):
            raise AssertionError("手套单独录制不应连接动捕")

        with tempfile.TemporaryDirectory() as temp:
            recorder = capture.Recorder(Path(temp) / "session", args)
            with patch.object(capture.Capture, "glove", glove), patch.object(capture.Capture, "mocap", forbidden):
                asyncio.run(capture.run(args, recorder))
            rows = [json.loads(line) for line in (recorder.directory / "glove_raw.jsonl").read_text().splitlines()]
            self.assertEqual([r["data"]["adc"][0] for r in rows], [12, 14])
            self.assertEqual(recorder.counts["mocap"], 0)
            self.assertEqual(recorder.counts["paired"], 0)
            self.assertTrue(recorder.metadata["capture_ok"])
            self.assertEqual(recorder.metadata["capture_mode"], "glove_only")


class OfflineTests(unittest.TestCase):
    def test_raw_tactile_and_mocap_keep_values_and_receipt_timing(self):
        records = importlib.import_module("modules.common.recordings")
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            glove = [{"received_monotonic_ns": t, "data": {"adc": adc}} for t, adc in
                     ((1000000000, list(range(45))), (1250000000, [30] * 45))]
            mocap = [{"received_monotonic_ns": 1000000000,
                      "data": {"frame_number": 9, "markers": [{"id": 42, "x": 1, "y": 2, "z": 3}]}},
                     {"received_monotonic_ns": 1250000000,
                      "data": {"frame_number": 10, "markers": []}}]
            for name, rows in (("glove_raw", glove), ("mocap_raw", mocap)):
                (directory / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            tactile = records.load_tactile(directory)
            points = records.load_mocap(directory)
            self.assertEqual(list(tactile.times), [0, 0.25])
            self.assertEqual(list(tactile.means[0]), [4, 13, 22, 31, 40])
            self.assertEqual(points.frames[0].markers[0]["id"], 42)
            self.assertEqual(points.frames[1].markers, ())
            self.assertIsNone(points.frames[0].adc)

    def test_tactile_window_has_its_own_controls_and_no_mocap_figure(self):
        records = importlib.import_module("modules.common.recordings")
        replay = importlib.import_module("modules.visualization.replay")
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "glove_raw.jsonl"
            path.write_text(''.join(json.dumps({"received_monotonic_ns": t,
                "data": {"adc": [i] * 45}}) + '\n' for i, t in ((10, 1), (20, 1000000001))))
            windows = replay.ReplayWindows(plt, records.load_tactile(path), view="tactile")
            try:
                self.assertIsNone(windows.mocap_figure)
                self.assertEqual(len(plt.get_fignums()), 1)
                self.assertEqual(windows.slider.ax.figure, windows.tactile_figure)
                windows.clock.seek(1)
                windows.refresh()
                self.assertEqual(float(windows.images[0].get_array()[0, 0]), 20)
            finally:
                windows.close()

    def test_bad_adc_is_rejected_before_plotting(self):
        records = importlib.import_module("modules.common.recordings")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "glove_raw.jsonl"
            for adc in ([1] * 44, [-1] * 45, [float("nan")] * 45):
                path.write_text(json.dumps({"received_monotonic_ns": 1, "data": {"adc": adc}}))
                with self.assertRaises(ValueError):
                    records.load_tactile(path)

    def test_mocap_window_clears_missing_points_without_a_tactile_window(self):
        records = importlib.import_module("modules.common.recordings")
        replay = importlib.import_module("modules.visualization.replay")
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "mocap_raw.jsonl"
            path.write_text(''.join(json.dumps({"received_monotonic_ns": t,
                "data": {"frame_number": i, "markers": markers}}) + '\n'
                for i, t, markers in ((1, 1, [{"id": 7, "x": 1, "y": 2, "z": 3}]),
                                      (2, 1000000001, []))))
            windows = replay.ReplayWindows(plt, records.load_mocap(path), view="mocap")
            try:
                self.assertIsNone(windows.tactile_figure)
                self.assertIsNotNone(windows.scatter)
                windows.clock.seek(1)
                windows.refresh()
                self.assertIsNone(windows.scatter)
            finally:
                windows.close()

    def test_offline_png_export_needs_no_device_packages_and_preserves_source(self):
        replay = importlib.import_module("modules.visualization.replay")
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            path = directory / "glove_raw.jsonl"
            original = json.dumps({"received_monotonic_ns": 1, "data": {"adc": [8] * 45}})
            path.write_text(original)
            with patch.dict("sys.modules", {"bleak": None, "zmq": None, "google.protobuf": None}):
                result = replay.main(["--input", str(path), "--save-preview", str(directory / "preview")], view="tactile")
            self.assertEqual(result, 0)
            self.assertTrue((directory / "preview/tactile.png").read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
            self.assertEqual(path.read_text(), original)


if __name__ == "__main__":
    unittest.main()
