"""Offline geometry/kinematics tests; no transports or physical devices."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
import hashlib
import subprocess

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from modules.retargeting.sparse_gaia import (
    GaiaModel, SparseAKO, fit_similarity, hand_local_tips, load_session,
    validate_mapping,
)
from modules.retargeting.sparse_offline import retarget_session

URDF = Path(__file__).resolve().parents[2] / "resources/robots/hands/gaia_hand_left/urdf/gaiahand20_left.urdf"


class GeometryTests(unittest.TestCase):
    def test_mapping_choices_match_visible_hand_markers(self):
        from modules.visualization.gaia_retarget_ui import marker_choices
        frame = {i: np.zeros(3) for i in [100038, 100039, 100040, 20100, 20101, 20102,
                                         101111, 101114, 101120, 101121, 101135]}
        back, fingers = marker_choices(frame, [20100, 20101, 20102])
        self.assertEqual(back, [20100, 20101, 20102, 101111, 101114, 101120, 101121, 101135])
        self.assertEqual(fingers, [101111, 101114, 101120, 101121, 101135])
        del frame[101111]
        _, fingers = marker_choices(frame, [20100, 20101, 20102])
        self.assertNotIn(101111, fingers)

    def test_preview_path_cannot_overwrite_original_recording(self):
        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp) / 'session'; session.mkdir()
            original = session / 'mocap_raw.jsonl'; original.write_text('keep original')
            result = subprocess.run([sys.executable, "-m", "modules.retargeting.glove_gaia",
                                     '--session', str(session), '--save-preview', str(original)],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('预览图不能写入', result.stderr)
            self.assertEqual(original.read_text(), 'keep original')

    def test_global_rotation_and_translation_do_not_move_local_tips(self):
        back = np.array([[0., 0, 0], [.02, 0, 0], [0, .03, 0]])
        tips = np.array([[.1, .1, .02], [.15, .04, 0]])
        rotation = np.array([[0., -1, 0], [1, 0, 0], [0, 0, 1]])
        result, error = hand_local_tips(back, back @ rotation.T + [3, 4, 5],
                                        tips @ rotation.T + [3, 4, 5])
        np.testing.assert_allclose(result, tips - back.mean(axis=0), atol=1e-12)
        self.assertLess(error, 1e-12)
        with self.assertRaises(ValueError):
            hand_local_tips(back * 0, back, tips)
        distorted = back.copy(); distorted[2] += [0, .02, 0]
        with self.assertRaises(ValueError):
            hand_local_tips(back, distorted, tips)

    def test_similarity_is_fixed_proper_rotation_with_uniform_scale(self):
        x = np.array([[0., 0, 0], [1, 0, 0], [0, 2, 0], [1, 2, 0], [2, 1, .1]])
        rotation = np.array([[0., -1, 0], [1, 0, 0], [0, 0, 1]])
        y = 1.7 * x @ rotation.T + [2, -3, 4]
        cal = fit_similarity(x, y)
        self.assertAlmostEqual(cal['scale'], 1.7)
        np.testing.assert_allclose(cal['rotation'], rotation, atol=1e-12)
        self.assertGreater(np.linalg.det(cal['rotation']), .999)
        np.testing.assert_allclose(cal['translation'], [2, -3, 4], atol=1e-12)
        self.assertLess(cal['rms_m'], 1e-12)

    def test_mapping_requires_five_unique_tips_units_and_separate_back(self):
        mapping = dict(hand='left', back_ids=[1, 2, 3],
                       fingers=dict(zip(('thumb', 'index', 'middle', 'ring', 'little'), range(4, 9))),
                       unit='mm', calibration_frame=0)
        validate_mapping(mapping)
        for invalid in [dict(mapping, unit='unknown'), dict(mapping, hand='right'),
                        dict(mapping, back_ids=[1, 1, 2]), dict(mapping, calibration_frame=-1),
                        dict(mapping, fingers=dict(mapping['fingers'], thumb=1)),
                        dict(mapping, fingers=dict(mapping['fingers'], thumb=5))]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_mapping(invalid)

    def test_recording_preserves_times_and_missing_points(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'mocap_raw.jsonl'
            path.write_text(''.join(json.dumps(dict(received_monotonic_ns=t, data=dict(
                frame_number=i, markers=markers))) + '\n' for i, (t, markers) in enumerate([
                    (1_000_000_000, [dict(id=7, x=1, y=2, z=3)]),
                    (1_100_000_000, [])])))
            recording = load_session(Path(tmp))
            np.testing.assert_allclose(recording['times'], [0, .1])
            self.assertEqual(recording['frames'][0][7].tolist(), [1, 2, 3])
            self.assertEqual(recording['frames'][1], {})


@unittest.skipUnless(URDF.is_file(), 'local Gaia left URDF unavailable')
class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = GaiaModel(URDF)

    def test_tip_jacobian_matches_finite_difference_and_mimic_limits(self):
        model = self.model
        self.assertEqual(len(model.joint_names), 20)
        self.assertEqual(len(model.control_names), 16)
        q = np.clip(np.full(16, .2), model.bounds[:, 0], model.bounds[:, 1])
        tips, jac, _ = model.fk(q)
        for i in range(16):
            delta = np.zeros(16); delta[i] = 1e-6
            numerical = (model.fk(q + delta)[0] - model.fk(q - delta)[0]) / 2e-6
            np.testing.assert_allclose(jac[:, :, i], numerical, atol=1e-7)
        full = model.full_angles(q)
        for finger in ('index', 'middle', 'ring', 'little'):
            i = model.joint_names.index('left_' + finger + '_joint_3')
            j = model.joint_names.index('left_' + finger + '_joint_4')
            self.assertEqual(full[i], full[j])
        self.assertTrue(np.all(np.linalg.norm(tips, axis=1) > .02))

    def test_sparse_optimizer_recovers_observed_tip_motion_within_limits(self):
        model = self.model
        q_true = model.neutral.copy()
        for i, name in enumerate(model.control_names):
            if name.endswith(('_joint_2', '_joint_3', '_joint_4')):
                q_true[i] = .45
        target = model.fk(q_true)[0]
        solver = SparseAKO(model, velocity_weight=0., position_weight=0.)
        start_error = np.linalg.norm(model.fk(model.neutral)[0] - target, axis=1).mean()
        result = solver.solve(target)
        self.assertTrue(result['valid'], result)
        self.assertLess(result['tip_error_m'], .004)
        self.assertLess(result['tip_error_m'], start_error * .15)
        q = result['controls']
        self.assertTrue(np.all(q >= model.bounds[:, 0] - 1e-8))
        self.assertTrue(np.all(q <= model.bounds[:, 1] + 1e-8))

    def test_loss_gradient_matches_numerical_gradient_with_regularization(self):
        solver = SparseAKO(self.model)
        q = np.clip(np.full(16, .2), self.model.bounds[:, 0], self.model.bounds[:, 1])
        tips = self.model.fk(q*.7)[0]
        targets = np.r_[tips, tips[1:]-tips[:1]]
        weights = np.array([5., 1, 1, 1, 1, 4, 4, 4, 4])
        _, gradient = solver.objective(q, targets, weights)
        numerical = []
        for i in range(16):
            delta = np.zeros(16); delta[i] = 1e-6
            numerical.append((solver.objective(q+delta, targets, weights)[0]
                              - solver.objective(q-delta, targets, weights)[0])/2e-6)
        np.testing.assert_allclose(gradient, numerical, atol=1e-6)

    def test_offline_mesh_view_seeks_and_marks_invalid_pose(self):
        import matplotlib
        matplotlib.use('Agg', force=True)
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'examples'))
        from modules.visualization.gaia_retarget_ui import TrajectoryView
        import matplotlib.pyplot as plt
        q = self.model.neutral.copy()
        tips = self.model.fk(q)[0]
        data = dict(times=np.array([0., .1]), controls=np.array([q, np.full_like(q, np.nan)]),
                    targets=np.array([tips, np.full_like(tips, np.nan)]), valid=np.array([True, False]),
                    tip_error_m=np.array([0., np.nan]), statuses=np.array(['ok', 'missing marker']))
        view = TrajectoryView(self.model, data)
        view.seek(.1)
        self.assertEqual(view.index, 1)
        self.assertIn('INVALID', view.status.get_text())
        view.figure.canvas.draw()
        view.seek(0.)
        self.assertIn('0.0 mm', view.status.get_text())
        view.figure.canvas.draw()
        plt.close(view.figure)

    def test_export_keeps_timestamps_and_marks_missing_frame_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); session = root / 'source'; session.mkdir()
            back = np.array([[0., 0, 0], [.02, 0, 0], [0, .03, 0]])
            tips = self.model.fk(self.model.neutral)[0] + back.mean(0)
            ids = list(range(1, 9))
            points = np.r_[back, tips]
            markers = [dict(id=i, **dict(zip('xyz', p))) for i, p in zip(ids, points)]
            rows = []
            for i, ms in enumerate([markers, markers[:-1], markers]):
                rows.append(dict(received_monotonic_ns=1_000_000_000 + i*100_000_000,
                                 data=dict(frame_number=70+i, markers=ms)))
            path = session / 'mocap_raw.jsonl'
            path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            before = path.read_bytes()
            mapping = dict(hand='left', back_ids=[1, 2, 3], fingers=dict(zip(FINGERS_TEST, range(4, 9))),
                           unit='m', calibration_frame=0,
                           session_source_sha256=hashlib.sha256(before).hexdigest())
            result = retarget_session(session, mapping, self.model, root / 'out', fps=20)
            np.testing.assert_allclose(result['times'], [0, .1, .2])
            np.testing.assert_array_equal(result['valid'], [True, False, True])
            self.assertTrue(np.isnan(result['angles'][1]).all())
            self.assertEqual(result['frame_numbers'].tolist(), [70, 71, 72])
            self.assertEqual(path.read_bytes(), before)
            self.assertTrue((root / 'out/gaia_left.csv').is_file())
            self.assertTrue((root / 'out/trajectory.npz').is_file())
            with self.assertRaises(ValueError):
                retarget_session(session, mapping, self.model, session / 'out')
            with self.assertRaises(ValueError):
                retarget_session(session, dict(mapping, session_source_sha256='bad'), self.model, root/'out')


FINGERS_TEST = ('thumb', 'index', 'middle', 'ring', 'little')


if __name__ == '__main__':
    unittest.main()
