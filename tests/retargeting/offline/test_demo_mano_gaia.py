from modules.common.paths import ROOT, DEX_SOURCE_ROOT
"""Protect MANO joint ordering and the actual Gaia numerical demo."""

import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from modules.mano.gaia_demo import compute_demo, mano_keypoints


def test_mano_keypoints_reorder_fingers_and_center_at_wrist():
    # Native MANO order is wrist, index, middle, pinky, ring, thumb, then tips.
    # A dropped reorder would silently assign different fingers to Gaia targets.
    joints = np.zeros((21, 3))
    joints[:, 0] = np.arange(21) + 10
    joints[:, 1:] = [20, 30]
    points = mano_keypoints(joints)
    assert points.shape == (21, 3)
    np.testing.assert_array_equal(points[0], [0, 0, 0])
    np.testing.assert_array_equal(points[:, 0], [
        0, 13, 14, 15, 16, 1, 2, 3, 17, 4, 5, 6, 18,
        10, 11, 12, 19, 7, 8, 9, 20,
    ])
    np.testing.assert_array_equal(points[:, 1:], np.zeros((21, 2)))


def test_native_smplx_16_joints_are_augmented_with_mesh_fingertips():
    # smplx 0.1.28 MANO returns 16 joints; tips must come from the mesh.
    joints = np.zeros((16, 3))
    joints[0] = [1, 2, 3]
    vertices = np.zeros((778, 3))
    vertices[[744, 320, 443, 554, 671]] = [
        [2, 2, 3], [1, 4, 3], [1, 2, 6], [5, 2, 3], [1, 7, 3],
    ]
    points = mano_keypoints(joints, vertices)
    np.testing.assert_array_equal(points[[4, 8, 12, 16, 20]], [
        [1, 0, 0], [0, 2, 0], [0, 0, 3], [4, 0, 0], [0, 5, 0],
    ])


@pytest.mark.parametrize('joints', [np.zeros((16, 3)), np.full((21, 3), np.nan)])
def test_mano_keypoints_reject_invalid_geometry(joints):
    with pytest.raises(ValueError, match='21, 3'):
        mano_keypoints(joints)


@pytest.mark.parametrize('scale', [0, -1, float('nan'), float('inf')])
def test_bad_scale_fails_before_model_loading(scale):
    with pytest.raises(ValueError, match='scale'):
        compute_demo(Path('missing.npz'), scale=scale)


def test_help_works_outside_repository_without_loading_graphics(tmp_path):
    script = ROOT / 'modules/mano/gaia_demo.py'
    result = subprocess.run(
        [sys.executable, str(script), '--help'], cwd=tmp_path,
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert '--mano-model-path' in result.stdout
    assert '--no-viewer' in result.stdout


@pytest.mark.skipif(not os.environ.get('MANO_MODEL_PATH'), reason='local MANO model required')
def test_real_mano_mean_and_flat_drive_gaia_with_mimic_joints():
    from modules.common.paths import HAND_URDF_DIR
    from modules.common.trajectory_io import normalize_trajectory

    urdf = ET.parse(HAND_URDF_DIR / 'gaia_hand/gaiahand20_right.urdf')
    limits = {
        joint.attrib['name']: (
            float(joint.find('limit').attrib['lower']),
            float(joint.find('limit').attrib['upper']),
        )
        for joint in urdf.findall('joint')
        if joint.find('limit') is not None
    }
    outputs = []
    for pose in ('mean', 'flat'):
        geometry, trajectory = compute_demo(Path(os.environ['MANO_MODEL_PATH']), pose)
        normalized = normalize_trajectory(trajectory, require_robot=True, require_human=True)
        assert geometry['vertices'].shape == (778, 3)
        assert np.isfinite(geometry['vertices']).all()
        # MANO is in metres; a unit mistake would put fingertips metres away.
        assert 0.05 < np.linalg.norm(normalized['human_data'][0], axis=1).max() < 0.3
        # Gaia fingers extend along +Z; thumb is on the +Y side of the palm.
        # Unaligned MANO coordinates extend along -X and make the robot curl.
        points = normalized['human_data'][0]
        assert points[[8, 12, 16, 20], 2].mean() > 0.08
        assert points[4, 1] > points[20, 1]
        assert normalized['data'].shape == (1, 20)
        qpos = normalized['data'][0]
        assert np.isfinite(qpos).all()
        names = normalized['meta_data']['joint_names']
        for name, angle in zip(names, qpos):
            lower, upper = limits[name]
            assert lower - 1e-7 <= angle <= upper + 1e-7
        for finger in ('index', 'middle', 'ring', 'little'):
            source = names.index(f'right_{finger}_joint_3')
            mimic = names.index(f'right_{finger}_joint_4')
            assert qpos[mimic] == pytest.approx(qpos[source])
        outputs.append(qpos)
    assert np.linalg.norm(outputs[0] - outputs[1]) > 0.01
