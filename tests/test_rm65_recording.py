"""Recorded wrist geometry must use the new calibration and full assembly FK."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from scipy.spatial.transform import Rotation


class RecordedWristTests(unittest.TestCase):
    def test_reading_uses_named_hand_and_keeps_invalid_roots_on_original_timeline(self):
        from modules.retargeting.rm65_recording import read_wrist_recording
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'metadata.json').write_text(json.dumps({'skeleton_space': 'local'}))
            records = []
            for i, confidence in enumerate((1., 0., 1.)):
                bone = dict(id=0, name='RightHand', parent_id=0, x=100., y=200., z=300.,
                            qx=0., qy=0., qz=0., qw=1., confidence=confidence)
                records.append(dict(received_monotonic_ns=1_000_000_000+i*100_000_000,
                    data=dict(frame_number=50+i, custom_skeletons=[
                        dict(id=3, name='RightHandSys1', type=1, bones=[bone])],
                        rigid_bodies=[dict(id=3, name='Rigid1', is_tracked=True,
                            x=400., y=0., z=0., qx=0., qy=0., qz=0., qw=1.)])))
            (root / 'mocap_raw.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in records))
            result = read_wrist_recording(root, 'mm', 'RightHandSys1')
            np.testing.assert_allclose(result['times'], [0., .1, .2])
            np.testing.assert_allclose(result['positions_m'][[0, 2]], [[.1, .2, .3]]*2)
            np.testing.assert_array_equal(result['valid'], [True, False, True])
            self.assertTrue(np.isnan(result['positions_m'][1]).all())
            self.assertEqual(result['rigid_ids'], [3])

    def test_calibration_applies_rotation_and_translation_to_both_position_and_orientation(self):
        from modules.retargeting.rm65_recording import transform_wrist, validate_transform
        transform = np.eye(4)
        transform[:3, :3] = Rotation.from_euler('z', 90, degrees=True).as_matrix()
        transform[:3, 3] = [1., 2., 3.]
        position, rotation = transform_wrist(np.array([[.1, .2, .3]]), np.eye(3)[None], transform, np.eye(3))
        np.testing.assert_allclose(position, [[.8, 2.1, 3.3]], atol=1e-12)
        np.testing.assert_allclose(rotation[0] @ [1., 0., 0.], [0., 1., 0.], atol=1e-12)
        bad = transform.copy(); bad[:3, :3] *= 2
        with self.assertRaises(ValueError):
            validate_transform(bad)

    def test_ik_recovers_reachable_wrist_pose_with_actual_mounted_hand_model(self):
        import mujoco
        from modules.retargeting.rm65_recording import ArmIK
        model = mujoco.MjModel.from_xml_path('/home/dx/文档/RMRobotProject/workflow/output/gaia_tool_urdf/rm65b_gaia20_fitted_preview.urdf')
        ik = ArmIK(model)
        known = np.array([.2, -.3, 1.1, -.2, .5, .1])
        position, rotation = ik.forward(known)
        result = ik.solve(position.copy(), rotation.copy(), known + .03)
        self.assertLess(result['position_error_mm'], .1)
        self.assertLess(result['orientation_error_deg'], .1)
        self.assertTrue(result['solver_success'])

    def test_intervals_split_at_invalid_frames_and_preserve_receipt_times(self):
        from modules.retargeting.rm65_recording import valid_intervals
        result = valid_intervals(np.array([0., .08, .2, .3, .45, .6]),
                                 np.array([True, True, False, True, True, True]))
        self.assertEqual(result, [dict(start_s=0., end_s=.08, duration_s=.08, frames=2),
                                  dict(start_s=.3, end_s=.6, duration_s=.3, frames=3)])


if __name__ == '__main__':
    unittest.main()
