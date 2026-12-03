from modules.common.paths import ROOT, DEX_SOURCE_ROOT
"""Frame order, pose conventions and numerical motion must survive ingestion."""

import json
import os
from pathlib import Path

import numpy as np
import pytest

from modules.mano import motion as mano_motion


def interhand_files(tmp_path):
    frames = {}
    metadata = {}
    # Two recordings touch numerically but must never be joined.
    for frame, seq in [(0, 'a'), (1, 'a'), (2, 'b'), (3, 'b'), (4, 'b'), (6, 'b')]:
        frames[str(frame)] = {'right': {
            'pose': [frame / 100] * 48,
            'shape': [0.2] * 10, 'trans': [0.1, 0.2, 0.3],
        }}
        metadata[str(frame)] = {'seq': seq}
    annotation = tmp_path / 'mano.json'
    data = tmp_path / 'joint_3d.json'
    annotation.write_text(json.dumps({'0': frames}))
    data.write_text(json.dumps({'0': metadata}))
    return annotation, data


def test_interhand_selects_single_contiguous_recording_and_mean_relative_pose(tmp_path):
    annotation, data = interhand_files(tmp_path)
    motion = mano_motion.load_interhand(annotation, data, max_frames=180)
    np.testing.assert_array_equal(motion['frame_indices'], [2, 3, 4])
    np.testing.assert_allclose(motion['poses'][:, 0], [0.02, 0.03, 0.04])
    np.testing.assert_allclose(motion['betas'], np.full((3, 10), 0.2))
    assert motion['flat_hand_mean'] is False
    assert motion['fps'] == 30
    assert motion['sequence_name'] == 'b'


def test_interhand_selectors_and_coco_metadata_deduplicate_cameras(tmp_path):
    annotation, _ = interhand_files(tmp_path)
    data = tmp_path / 'data.json'
    data.write_text(json.dumps({'images': [
        {'capture': 0, 'seq_name': seq, 'frame_idx': frame, 'camera': cam}
        for frame, seq in [(0, 'a'), (1, 'a'), (2, 'b'), (3, 'b'), (4, 'b')]
        for cam in ('one', 'two')
    ]}))
    motion = mano_motion.load_interhand(
        annotation, data, capture_id='0', sequence_name='b', start_frame=3, max_frames=2,
    )
    np.testing.assert_array_equal(motion['frame_indices'], [3, 4])


def test_interhand_missing_right_fit_splits_the_motion(tmp_path):
    annotation, data = interhand_files(tmp_path)
    payload = json.loads(annotation.read_text())
    payload['0']['3']['right'] = None
    annotation.write_text(json.dumps(payload))
    motion = mano_motion.load_interhand(annotation, data)
    np.testing.assert_array_equal(motion['frame_indices'], [0, 1])
    with pytest.raises(ValueError, match='contiguous|available'):
        mano_motion.load_interhand(annotation, data, sequence_name='b', start_frame=3)


def test_npz_round_trip_keeps_mean_convention_and_source_frame_numbers(tmp_path):
    annotation, data = interhand_files(tmp_path)
    source = mano_motion.load_interhand(annotation, data)
    path = tmp_path / 'sequence.npz'
    mano_motion.save_motion(path, source)
    result = mano_motion.load_motion(path)
    for key in ('poses', 'betas', 'frame_indices'):
        np.testing.assert_array_equal(result[key], source[key])
    assert result['flat_hand_mean'] is False
    assert result['fps'] == 30


@pytest.mark.parametrize('change', [
    {'poses': np.zeros((0, 48))}, {'poses': np.full((3, 48), np.nan)},
    {'poses': np.zeros((3, 45))}, {'fps': 0}, {'fps': float('inf')},
    {'betas': np.zeros((2, 10))}, {'flat_hand_mean': 'false'},
    {'frame_indices': np.array([1, 3, 4])},
])
def test_rejects_invalid_motion_before_model_loading(change):
    motion = dict(poses=np.zeros((3, 48)), betas=np.zeros(10), fps=30,
                  flat_hand_mean=False, frame_indices=np.arange(3))
    motion.update(change)
    with pytest.raises(ValueError):
        mano_motion.validate_motion(motion)


@pytest.mark.skipif(not os.environ.get('MANO_MODEL_PATH'), reason='local MANO model required')
def test_real_motion_changes_both_mano_geometry_and_gaia_angles():
    from modules.mano.gaia_demo import compute_demo

    motion = mano_motion.validate_motion(dict(
        poses=np.zeros((3, 48)), betas=np.zeros(10), fps=30, flat_hand_mean=False,
    ))
    # Different input finger pose; root changes alone must be ignored in fixed-wrist mode.
    motion['poses'][1, 3:] = 0.15
    motion['poses'][2, :3] = [0.3, 0.2, 0.1]
    geometry, trajectory = mano_motion.retarget_motion(
        Path(os.environ['MANO_MODEL_PATH']), motion, smooth=1,
    )
    assert geometry['vertices'].shape == (3, 778, 3)
    assert trajectory['data'].shape == (3, 20)
    assert np.isfinite(trajectory['data']).all()
    assert np.linalg.norm(geometry['vertices'][1] - geometry['vertices'][0]) > 0.001
    assert np.linalg.norm(trajectory['data'][1] - trajectory['data'][0]) > 0.001
    np.testing.assert_allclose(geometry['vertices'][2], geometry['vertices'][0], atol=1e-7)
    mean, _ = compute_demo(Path(os.environ['MANO_MODEL_PATH']), pose='mean')
    np.testing.assert_allclose(geometry['vertices'][0], mean['vertices'], atol=1e-7)
    np.testing.assert_array_equal(trajectory['meta_data']['frame_indices'], [0, 1, 2])


@pytest.mark.skipif(not os.environ.get('MANO_MODEL_PATH'), reason='local MANO model required')
def test_geometry_frontend_can_be_shared_without_a_gaia_solver():
    motion = mano_motion.validate_motion(dict(poses=np.zeros((2,48)), fps=24))
    geometry, joints = mano_motion.generate_mano_geometry(os.environ['MANO_MODEL_PATH'], motion)
    assert geometry['vertices'].shape == (2,778,3)
    assert joints.shape == (2,21,3)
    np.testing.assert_allclose(joints[:,0], 0, atol=1e-8)
    np.testing.assert_allclose(joints[0], joints[1], atol=1e-8)
