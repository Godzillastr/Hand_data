"""Live display must never discard samples from the recording stream."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from modules.common import capture


def arguments(**changes):
    values = dict(demo=True, mocap_only=False, glove_only=False,
                  coordinate_unit="unknown", up_axis="unknown", skeleton_space="local",
                  max_delta_ms=30, print_hz=1, data_timeout=5, duration=0.12,
                  name="TG124-R", vmax=500, history_seconds=30, fps=20)
    return argparse.Namespace(**(values | changes))


class LiveRecordingTests(unittest.TestCase):
    def test_ctrl_c_inside_tk_callback_requests_stop_and_waits_for_late_notifications(self):
        import tkinter
        from modules.visualization.capture_tactile import LiveTactileCapture
        args = arguments(demo=False, glove_only=True, duration=None)
        callback_errors = []

        class TkReporter:
            def _report_exception(self):
                callback_errors.append(sys.exc_info()[0])

        async def glove(receiver):
            receiver.emit(capture.make_sample("glove", 1, {"adc": [1] * 45}))
            try:
                await receiver.stop.wait()
            finally:
                await asyncio.sleep(0.35)
                receiver.emit(capture.make_sample("glove", 2, {"adc": [2] * 45}))

        old_handler = signal.getsignal(signal.SIGINT)
        with tempfile.TemporaryDirectory() as temp:
            recorder = capture.Recorder(Path(temp) / "session", args)
            live = LiveTactileCapture(plt, args, recorder)
            original_update = live.plot.update_frame

            def interrupt_during_plot(*args, **kwargs):
                original_update(*args, **kwargs)
                signal.raise_signal(signal.SIGINT)

            with patch.object(capture.Capture, "glove", glove):
                try:
                    live.start()
                    deadline = time.monotonic() + 3
                    while recorder.counts["glove"] == 0 and time.monotonic() < deadline:
                        time.sleep(0.01)
                    self.assertGreater(recorder.counts["glove"], 0)
                    with patch.object(live.plot, "update_frame", interrupt_during_plot):
                        tkinter.CallWrapper(live.tick, None, TkReporter())()
                    self.assertEqual(callback_errors, [], "Tk must not swallow Ctrl+C as a callback error")
                    self.assertTrue(live.state.stop.is_set())
                finally:
                    live.finish()
            rows = [json.loads(line) for line in (recorder.directory / "glove_raw.jsonl").read_text().splitlines()]
            self.assertEqual([r["sequence"] for r in rows], [1, 2])
            self.assertTrue(all(stream.closed for stream in recorder.files.values()))
            self.assertEqual(signal.getsignal(signal.SIGINT), old_handler)

    def test_slow_display_keeps_latest_frame_but_records_every_notification_including_shutdown(self):
        from modules.visualization.capture_tactile import LiveTactileState
        state = LiveTactileState()
        args = arguments(demo=False, duration=None)

        async def glove(receiver):
            for sequence in range(1, 101):
                receiver.emit(capture.make_sample("glove", sequence, {"adc": [sequence] * 45}))
            state.stop.set()
            try:
                await receiver.stop.wait()
            finally:
                await asyncio.sleep(0.02)
                receiver.emit(capture.make_sample("glove", 101, {"adc": [101] * 45}))

        async def mocap(receiver):
            receiver.emit(capture.make_sample("mocap", 1, {
                "frame_number": 1, "markers": [{"id": 7, "x": 1, "y": 2, "z": 3}]}))
            await receiver.stop.wait()

        with tempfile.TemporaryDirectory() as temp:
            recorder = capture.Recorder(Path(temp) / "session", args)
            with patch.object(capture.Capture, "glove", glove), patch.object(capture.Capture, "mocap", mocap):
                asyncio.run(asyncio.wait_for(capture.run(args, recorder, preview=state), 3))
            rows = [json.loads(line) for line in (recorder.directory / "glove_raw.jsonl").read_text().splitlines()]
            self.assertEqual([r["sequence"] for r in rows], list(range(1, 102)))
            self.assertEqual(recorder.counts["paired"], 101)
            self.assertEqual(state.take_latest().data["adc"], [101] * 45)
            self.assertIsNone(state.take_latest())
            self.assertTrue(all(stream.closed for stream in recorder.files.values()))
            self.assertTrue(recorder.metadata["capture_ok"])

    def test_demo_updates_real_plot_and_finishes_recording(self):
        from modules.visualization.capture_tactile import LiveTactileCapture
        args = arguments()
        with tempfile.TemporaryDirectory() as temp:
            recorder = capture.Recorder(Path(temp) / "session", args)
            live = LiveTactileCapture(plt, args, recorder)
            try:
                live.start()
                live.worker.join(timeout=3)
                self.assertFalse(live.worker.is_alive())
                live.tick()
                self.assertEqual([line.get_label() for line in live.plot.trend_lines],
                                 ["拇指", "食指", "中指", "无名指", "小指"])
                raw = [json.loads(line) for line in (recorder.directory / "glove_raw.jsonl").read_text().splitlines()]
                self.assertGreater(len(raw), 1)
                self.assertEqual(live.plot.images[0].get_array().flatten().tolist(), raw[-1]["data"]["adc"][:9])
                self.assertEqual(len(live.plot.trend_lines[0].get_ydata()), 1)
                self.assertTrue(recorder.metadata["capture_ok"])
                self.assertFalse(plt.fignum_exists(live.plot.figure.number))
            finally:
                live.finish()

    def test_window_close_stops_capture_and_saves_metadata(self):
        from modules.visualization.capture_tactile import LiveTactileCapture
        args = arguments(duration=None)
        with tempfile.TemporaryDirectory() as temp:
            recorder = capture.Recorder(Path(temp) / "session", args)
            live = LiveTactileCapture(plt, args, recorder)
            try:
                live.start()
                deadline = time.monotonic() + 3
                while recorder.counts["glove"] == 0 and time.monotonic() < deadline:
                    time.sleep(0.01)
                live.close()
                live.finish()
                self.assertFalse(live.worker.is_alive())
                self.assertGreater(recorder.counts["glove"], 0)
                self.assertEqual(recorder.counts["glove"], recorder.counts["paired"])
                metadata = json.loads((recorder.directory / "metadata.json").read_text())
                self.assertTrue(metadata["capture_ok"])
                self.assertTrue(all(stream.closed for stream in recorder.files.values()))
            finally:
                live.finish()

    def test_capture_failure_reaches_gui_caller_after_files_close(self):
        from modules.visualization.capture_tactile import LiveTactileCapture
        args = arguments(demo=False, glove_only=True)

        async def broken_glove(receiver):
            raise ConnectionError("fixture connection failed")

        with tempfile.TemporaryDirectory() as temp:
            recorder = capture.Recorder(Path(temp) / "session", args)
            live = LiveTactileCapture(plt, args, recorder)
            with patch.object(capture.Capture, "glove", broken_glove):
                live.start()
                live.worker.join(timeout=3)
                self.assertFalse(live.worker.is_alive())
                live.tick()
                with self.assertRaisesRegex(RuntimeError, "fixture connection failed"):
                    live.finish()
            self.assertFalse(recorder.metadata["capture_ok"])
            self.assertTrue(all(stream.closed for stream in recorder.files.values()))


class LiveEntryTests(unittest.TestCase):
    def test_live_mode_rejects_offline_input_before_creating_a_session(self):
        result = subprocess.run([sys.executable, "workflow/display/glove_mocap_replay.py",
            "--live", "--input", "output/combined/existing"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("不能与离线 --input 同时使用", result.stderr)

    def test_live_launcher_waits_for_receiver_cleanup_after_ctrl_c(self):
        # A real child needs longer than Popen.wait's 250 ms interrupt grace.
        # Killing it on KeyboardInterrupt would discard the final saved file.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            child = root / "record-python"
            child.write_text('#!' + sys.executable + '\n'
                'import signal, time\nfrom pathlib import Path\n'
                f'root = Path({str(root)!r})\n'
                'def stop(*args):\n'
                '    time.sleep(0.45)\n'
                '    (root / "saved").write_text("drained")\n'
                '    raise SystemExit(0)\n'
                'signal.signal(signal.SIGINT, stop)\n'
                '(root / "ready").touch()\n'
                'while True: time.sleep(0.01)\n')
            child.chmod(0o755)
            code = ('from workflow._runner import run_module; import sys; '
                    'raise SystemExit(run_module("unused", [], "capture", sys.argv[1], wait_on_interrupt=True))')
            process = subprocess.Popen([sys.executable, "-c", code, str(child)],
                                       start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                deadline = time.monotonic() + 3
                while not (root / "ready").exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.01)
                self.assertTrue((root / "ready").exists())
                os.killpg(process.pid, signal.SIGINT)
                stdout, stderr = process.communicate(timeout=3)
                self.assertEqual(process.returncode, 0, stderr.decode())
                self.assertEqual((root / "saved").read_text(), "drained")
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.communicate()


if __name__ == "__main__":
    unittest.main()
