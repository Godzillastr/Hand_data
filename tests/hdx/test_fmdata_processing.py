"""Verify identity, missing observations, impulse rejection and filter audit."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
from modules.mocap import processing
from modules.visualization import fmdata as trajectory


def recording_for(positions, frames=None, times=None):
    positions = np.asarray(positions, dtype=np.float32)
    frames = np.arange(len(positions), dtype=np.int32) if frames is None else np.asarray(frames, dtype=np.int32)
    count = int(frames[-1]) + 1
    stamps = np.rint(np.arange(count) / 120 * 1e6).astype(np.int64) if times is None else np.rint(np.asarray(times) * 1e6).astype(np.int64)
    times = stamps.astype(float) / 1e6
    counts = np.zeros(count, dtype=np.int32)
    counts[frames] += 1
    return trajectory.Recording(Path("synthetic.fmdata"), {"unit": "mm", "sha256": "synthetic", "frame_rate_hz": 120},
                                np.arange(1, count + 1), stamps, times, counts,
                                {300: trajectory.Track(300, "Marker300", frames, positions)})


class ProcessingTests(unittest.TestCase):
    def setUp(self):
        root = ROOT / ".tmp_fmdata_tests"
        root.mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.directory = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_stationary_noise_reduced_without_modifying_source(self):
        source = recording_for(np.random.default_rng(14).normal(0, 1, (360, 3)))
        original = source.tracks[300].positions.copy()
        result, audits, report = processing.process_recording(source, processing.config_template(source))
        self.assertLess(np.std(result.tracks[300].positions[30:-30]), np.std(original[30:-30]) * 0.6)
        np.testing.assert_array_equal(source.tracks[300].positions, original)
        self.assertEqual(report["rejected"], 0)
        self.assertEqual(report["interpolated"], 0)
        self.assertEqual(trajectory.fixed_marker_numbers(result), {300: 1})

    def test_isolated_spike_is_flagged_repaired_and_retains_original(self):
        positions = np.zeros((100, 3))
        positions[50, 0] = 50
        source = recording_for(positions)
        result, audits, report = processing.process_recording(source, processing.config_template(source))
        self.assertEqual(report["rejected"], 1)
        self.assertEqual(report["interpolated"], 1)
        self.assertEqual(audits[300].raw[50, 0], 50)
        self.assertTrue(audits[300].flags[50] & processing.REJECTED)
        self.assertTrue(audits[300].flags[50] & processing.INTERPOLATED)
        np.testing.assert_allclose(result.tracks[300].positions, 0, atol=1e-9)

    def test_fast_continuous_motion_is_not_rejected_as_spike(self):
        positions = np.zeros((100, 3))
        positions[:, 0] = np.arange(100) * 30
        source = recording_for(positions)
        _, audits, report = processing.process_recording(source, processing.config_template(source))
        self.assertEqual(report["rejected"], 0)
        self.assertTrue(np.isfinite(audits[300].filtered).all())

    def test_short_gap_interpolated_but_long_gap_not_bridged_or_smoothed(self):
        source = recording_for([[0, 0, 0], [0, 0, 0], [0, 0, 0], [100, 0, 0], [100, 0, 0]], frames=[0, 1, 3, 20, 21])
        _, audits, report = processing.process_recording(source, processing.config_template(source))
        audit = audits[300]
        np.testing.assert_array_equal(audit.filtered[2], [0, 0, 0])
        self.assertTrue(np.isnan(audit.filtered[4:20]).all())
        np.testing.assert_array_equal(audit.filtered[20:], [[100, 0, 0]] * 2)
        self.assertEqual(report["interpolated"], 1)

    def test_interpolation_uses_real_timestamps_and_speed_gate(self):
        source = recording_for([[0, 0, 0], [12, 0, 0]], frames=[0, 2], times=[0, 0.01, 0.03])
        config = processing.config_template(source)
        config["filters"]["bidirectional"] = False
        config["filters"]["min_cutoff_hz"] = 1e9
        result, audits, _ = processing.process_recording(source, config)
        self.assertAlmostEqual(audits[300].filtered[1, 0], 4, places=5)
        config["filters"]["max_gap_speed_mm_s"] = 100
        _, audits, _ = processing.process_recording(source, config)
        self.assertTrue(np.isnan(audits[300].filtered[1]).all())

    def test_process_false_keeps_coordinates_and_missing_samples(self):
        source = recording_for([[0, 0, 0], [30, 0, 0]], frames=[0, 2])
        config = processing.config_template(source)
        config["markers"]["1"].update(role="wrist", label="腕部", process=False)
        result, audits, report = processing.process_recording(source, config)
        np.testing.assert_array_equal(result.tracks[300].positions, source.tracks[300].positions)
        np.testing.assert_array_equal(result.tracks[300].frame_indices, [0, 2])
        self.assertEqual(report["interpolated"], 0)

    def test_geometry_flags_do_not_force_coordinates_or_merge_ids(self):
        source = recording_for(np.zeros((30, 3)))
        other = np.tile([20., 0., 0.], (30, 1))
        other[15, 0] = 40
        source.tracks[100] = trajectory.Track(100, "other", np.arange(30), other)
        source.marker_counts += 1
        config = processing.config_template(source)
        for attrs in config["markers"].values():
            attrs["process"] = False
        config["rigid_groups"] = [{"name": "confirmed_pair", "numbers": [1, 2], "tolerance_mm": 3}]
        result, audits, report = processing.process_recording(source, config)
        self.assertTrue(audits[100].flags[15] & processing.GEOMETRY_SUSPECT)
        np.testing.assert_array_equal(result.tracks[100].positions, other)
        self.assertEqual(report["geometry"][0]["suspect_frames"], 1)

    def test_bad_config_cannot_reassign_ids_or_use_other_recording(self):
        source = recording_for(np.zeros((10, 3)))
        for field, value in (("recording_sha256", "other"), ("filters", {"beta": float("nan")})):
            config = processing.config_template(source)
            config[field] = value
            with self.assertRaises(ValueError):
                processing.process_recording(source, config)
        for field, value in (("marker_id", 999), ("role", "head")):
            config = processing.config_template(source)
            config["markers"]["1"][field] = value
            with self.assertRaises(ValueError):
                processing.process_recording(source, config)

    def test_result_roundtrip_keeps_fixed_numbers_roles_and_audit(self):
        source = recording_for([[0, 0, 0], [3, 0, 0]], frames=[0, 2])
        config = processing.config_template(source)
        config["markers"]["1"].update(role="fingertip", finger="index", segment="distal", label="食指指尖")
        processed, audits, report = processing.process_recording(source, config)
        output = self.directory / "result"
        processing.save_result(processed, audits, report, config, output)
        restored = processing.load_processed(output / "processed.npz")
        np.testing.assert_array_equal(restored.tracks[300].positions, processed.tracks[300].positions)
        self.assertEqual(trajectory.fixed_marker_numbers(restored), {300: 1})
        meta, _ = trajectory.browser_payload(restored, [300])
        self.assertEqual(meta["attributes"]["1"]["label"], "食指指尖")
        self.assertIn("已滤波", meta["name"])
        self.assertIn("interpolated", (output / "coordinates.csv").read_text(encoding="utf-8-sig"))
        with self.assertRaises(FileExistsError):
            processing.save_result(processed, audits, report, config, output)

    def test_actual_recording_preserves_all_id_bindings_and_source_hash(self):
        if not trajectory.DEFAULT_FILE.is_file():
            self.skipTest("Supplied recording absent")
        source = trajectory.load_fmdata(trajectory.DEFAULT_FILE)
        original = copy.deepcopy(source.tracks[100001].positions)
        result, audits, report = processing.process_recording(source, processing.config_template(source))
        self.assertEqual(trajectory.fixed_marker_numbers(source), trajectory.fixed_marker_numbers(result))
        self.assertEqual(report["source_sha256"], source.metadata["sha256"])
        np.testing.assert_array_equal(source.tracks[100001].positions, original)
        self.assertEqual(set(audits), set(source.tracks))
        self.assertEqual(sum(len(t.positions) for t in result.tracks.values()), result.marker_counts.sum())


if __name__ == "__main__":
    unittest.main()
