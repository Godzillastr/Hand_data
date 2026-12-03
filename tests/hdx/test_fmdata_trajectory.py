"""Validate recording layouts, exact-frame positions and numbered markers."""

import csv
import importlib.util
from pathlib import Path
import struct
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
from modules.visualization import fmdata as trajectory
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]


class FmdataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not trajectory.DEFAULT_FILE.is_file():
            raise unittest.SkipTest("Provided fmdata recording is absent")
        cls.recording = trajectory.load_fmdata(trajectory.DEFAULT_FILE)

    def setUp(self):
        self.temp_root = (ROOT / ".tmp_fmdata_tests").resolve()
        self.temp_root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=self.temp_root)
        self.directory = Path(self.temp.name).resolve()
        self.assertTrue(self.directory.is_relative_to(self.temp_root))

    def tearDown(self):
        plt.close("all")
        self.assertTrue(self.directory.resolve().is_relative_to(self.temp_root))
        self.temp.cleanup()

    def test_target_file_all_frames_and_observations(self):
        recording = self.recording
        self.assertEqual(len(recording.frame_numbers), 2143)
        self.assertEqual(len(recording.tracks), 122)
        self.assertEqual(recording.metadata["unit"], "mm")
        self.assertEqual(recording.metadata["frame_rate_hz"], 120)
        self.assertAlmostEqual(recording.duration, 17.851623, places=6)
        self.assertTrue(np.all(np.diff(recording.timestamps_us) > 0))
        self.assertEqual(sum(len(t.frame_indices) for t in recording.tracks.values()), 33547)
        self.assertEqual((int(recording.marker_counts.min()), int(recording.marker_counts.max())), (3, 21))
        first = recording.tracks[100001]
        self.assertEqual(first.name, "Marker100001")
        np.testing.assert_allclose(first.positions[0], [134.14188, 16.26755, -32.16044], atol=0.001)

    def test_second_recording_full_layout(self):
        path = trajectory.DEFAULT_FILE.with_name("Data 2026-11-11 21-40-01.fmdata")
        if not path.is_file():
            self.skipTest("Second supplied recording absent")
        recording = trajectory.load_fmdata(path)
        self.assertEqual(len(recording.frame_numbers), 7143)
        self.assertEqual(len(recording.tracks), 410)
        self.assertAlmostEqual(recording.duration, 59.520921, places=6)
        self.assertEqual(sum(len(t.frame_indices) for t in recording.tracks.values()), 149066)

    def test_frame_markers_never_reuse_past_or_future_observations(self):
        recording = self.recording
        for end in (0, 0.004, 0.5, 2, 8, 12, recording.duration):
            with self.subTest(end=end):
                current, markers = trajectory.frame_markers(recording, reversed(sorted(recording.tracks)), end)
                self.assertLessEqual(recording.times_s[current], end)
                if current + 1 < len(recording.times_s):
                    self.assertGreater(recording.times_s[current + 1], end)
                self.assertEqual(len(markers), recording.marker_counts[current])
                self.assertEqual(list(markers), sorted(markers))
                for marker_id, track in recording.tracks.items():
                    matches = np.flatnonzero(track.frame_indices == current)
                    self.assertEqual(marker_id in markers, bool(len(matches)))
                    if len(matches):
                        np.testing.assert_array_equal(markers[marker_id], track.positions[matches[0]])

    def test_frame_markers_respect_original_id_filter(self):
        selected = [100001]
        for end in (0, 8, self.recording.duration):
            _, markers = trajectory.frame_markers(self.recording, selected, end)
            self.assertTrue(set(markers).issubset(selected))

    def test_plot_has_only_current_points_and_fixed_labels_after_seeking(self):
        recording = self.recording
        player = trajectory.MarkerPlayer(plt, recording, sorted(recording.tracks), static=True)
        for end in (2, 8, 15, 4):
            player.render(end)
            _, expected = trajectory.frame_markers(recording, recording.tracks, end)
            labels = []
            for marker_id, (head, label) in player.artists.items():
                self.assertEqual(head.get_visible(), marker_id in expected)
                self.assertEqual(label.get_visible(), marker_id in expected)
                self.assertEqual(head.get_linestyle(), "None")
                if marker_id in expected:
                    np.testing.assert_allclose(np.column_stack(head.get_data_3d()), [expected[marker_id]])
                    np.testing.assert_allclose(label.get_position_3d(), expected[marker_id])
                    self.assertEqual(label.get_text(), str(player.marker_numbers[marker_id]))
                    labels.append(int(label.get_text()))
            self.assertEqual(sorted(labels), sorted(player.marker_numbers[i] for i in expected))
        from matplotlib.text import Text
        for azimuth in (-62, 30):
            player.ax.view_init(elev=24, azim=azimuth)
            player.figure.canvas.draw()
            renderer = player.figure.canvas.get_renderer()
            bounds = [Text.get_window_extent(label, renderer) for _, label in player.artists.values() if label.get_visible()]
            for index, box in enumerate(bounds):
                self.assertFalse(any(box.overlaps(other) for other in bounds[index + 1:]))
        player.timer.stop()

    def test_fixed_identity_survives_occlusion_new_ids_restarts_and_filters(self):
        # A later ID sorts before both old IDs, but must not take their numbers.
        recording = trajectory.Recording(
            Path("synthetic.fmdata"), {"frame_rate_hz": 1, "unit": "mm"},
            np.array([1, 2, 3]), np.array([0, 1000000, 2000000]), np.array([0., 1., 2.]),
            np.array([2, 2, 2]), {
                300: trajectory.Track(300, "B", np.array([0, 2]), np.array([[0., 0., 0.], [1., 0., 0.]])),
                100: trajectory.Track(100, "new", np.array([1]), np.array([[0., 1., 0.]])),
                200: trajectory.Track(200, "A", np.array([0, 1, 2]), np.array([[0., 0., 1.]] * 3)),
            },
        )
        player = trajectory.MarkerPlayer(plt, recording, sorted(recording.tracks), static=True)
        self.assertEqual(player.marker_numbers, {200: 1, 300: 2, 100: 3})
        for position in (0, 1, 2, 1, 0):
            player.render(position)
            self.assertEqual(player.artists[200][1].get_text(), "1")
            self.assertEqual(player.artists[300][1].get_text(), "2")
            self.assertEqual(player.artists[300][1].get_visible(), position != 1)
            if position == 1:
                self.assertEqual(player.artists[100][1].get_text(), "3")
            for row, marker_id in zip(player.legend_texts, sorted(
                trajectory.frame_markers(recording, recording.tracks, position)[1], key=player.marker_numbers.__getitem__
            )):
                self.assertEqual(row.get_text(), f"{player.marker_numbers[marker_id]:>2}  →  {marker_id}")
        recording.tracks = dict(reversed(list(recording.tracks.items())))
        restarted = trajectory.MarkerPlayer(plt, recording, [300], start=2, static=True)
        self.assertEqual(restarted.marker_numbers, player.marker_numbers)
        self.assertEqual(restarted.artists[300][1].get_text(), "2")
        player.timer.stop()
        restarted.timer.stop()

    def test_rejects_truncation_wrong_version_and_bad_footer(self):
        raw = trajectory.DEFAULT_FILE.read_bytes()
        cases = {
            "truncated": raw[:-15],
            "version": raw.replace(b"V100R001C01B024", b"V100R001C01B999", 1),
            "footer": raw[:-4] + struct.pack("<I", 999),
        }
        for name, data in cases.items():
            path = self.directory / f"{name}.fmdata"
            path.write_bytes(data)
            with self.subTest(name=name), self.assertRaises(trajectory.FormatError):
                trajectory.load_fmdata(path)

    def test_browser_binary_preserves_exact_frames_fixed_numbers_and_filters(self):
        recording = self.recording
        numbering = trajectory.fixed_marker_numbers(recording)
        for selected in (sorted(recording.tracks), [100001]):
            meta, binary = trajectory.browser_payload(recording, selected, start=8, speed=0.5)
            count, observations = meta["frameCount"], meta["observationCount"]
            times = np.frombuffer(binary, dtype="<f8", count=count)
            offsets = np.frombuffer(binary, dtype="<u4", count=count + 1, offset=count * 8)
            number_offset = count * 8 + (count + 1) * 4
            numbers = np.frombuffer(binary, dtype="<u4", count=observations, offset=number_offset)
            positions = np.frombuffer(binary, dtype="<f4", offset=number_offset + observations * 4).reshape(-1, 3)
            np.testing.assert_array_equal(times, recording.times_s)
            self.assertEqual(int(offsets[-1]), observations)
            self.assertEqual(meta["start"], 8)
            self.assertEqual(meta["speed"], 0.5)
            for frame in (0, 600, int(np.argmin(recording.marker_counts)), count - 1):
                _, markers = trajectory.frame_markers(recording, selected, times[frame])
                expected = {numbering[i]: position for i, position in markers.items()}
                a, b = offsets[frame:frame + 2]
                self.assertEqual(list(numbers[a:b]), sorted(expected))
                for number, xyz in zip(numbers[a:b], positions[a:b]):
                    np.testing.assert_array_equal(xyz, expected[int(number)])
                    self.assertIn(meta["idByNumber"][int(number)], markers)
            for i in selected:
                self.assertEqual(meta["idByNumber"][numbering[i]], i)

    def test_browser_server_serves_only_viewer_and_recording_resources(self):
        import json
        meta, binary = trajectory.browser_payload(self.recording, [100001])
        with trajectory.browser_server(meta, binary) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            address = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(address + "/", timeout=5) as response:
                    self.assertIn(b"<canvas", response.read())
                with urlopen(address + "/metadata.json", timeout=5) as response:
                    self.assertEqual(json.load(response), meta)
                with urlopen(address + "/frames.bin", timeout=5) as response:
                    self.assertEqual(response.read(), binary)
                with self.assertRaises(HTTPError) as caught:
                    urlopen(address + "/README.md", timeout=5)
                self.assertEqual(caught.exception.code, 404)
            finally:
                server.shutdown()
                worker.join(timeout=5)

    def test_csv_preserves_all_observations_and_never_overwrites(self):
        path = self.directory / "markers.csv"
        trajectory.export_csv(self.recording, path)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 33547)
        self.assertEqual(rows[0]["marker_id"], "100001")
        self.assertEqual(rows[0]["unit"], "mm")
        self.assertEqual(rows[-1]["frame"], "2143")
        with self.assertRaises(FileExistsError):
            trajectory.export_csv(self.recording, path)


if __name__ == "__main__":
    unittest.main()
