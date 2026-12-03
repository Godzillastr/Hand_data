from modules.common.paths import ROOT, DEX_SOURCE_ROOT
"""Real upstream method integration: no solver doubles."""
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip('mujoco', reason='optional mimic runtime required')


POINTS = np.load(Path(__file__).with_name('mano_keypoints_reference.npz'))['human_data']


@pytest.mark.parametrize('method', ['joint_angle', 'hybrid', 'ako', 'keyvector', 'dexpilot'])
def test_real_method_moves_and_respects_gaia_constraints(method, tmp_path):
    from modules.retargeting.mimic_backend import create_retargeter
    retarget = create_retargeter(method, model_dir=tmp_path, smooth=1)
    qpos = np.stack([retarget(p) for p in POINTS])
    assert qpos.shape == (3,20)
    assert np.isfinite(qpos).all()
    assert np.linalg.norm(qpos[-1] - qpos[0]) > .01
    assert np.all(qpos >= retarget.joint_limits[:,0] - 1e-7)
    assert np.all(qpos <= retarget.joint_limits[:,1] + 1e-7)
    for f in ['index','middle','ring','little']:
        names = retarget.joint_names
        np.testing.assert_allclose(qpos[:,names.index(f'right_{f}_joint_4')],
                                   qpos[:,names.index(f'right_{f}_joint_3')], atol=1e-7)
    retarget.reset()
    np.testing.assert_allclose(retarget(POINTS[0]), qpos[0], atol=2e-5)


def test_joint_angle_coupled_angles_are_not_halved(tmp_path):
    from modules.retargeting.mimic_backend import create_retargeter
    retarget = create_retargeter('joint_angle', model_dir=tmp_path, smooth=1)
    q = retarget(POINTS[0])
    # Independent upstream human IK: first sample index PIP = -0.5627 rad.
    # Both joint_3 and its coupled joint_4 must map to +0.5627, not +0.2813.
    assert q[retarget.joint_names.index('right_index_joint_3')] == pytest.approx(.563, abs=.002)


def test_bad_input_does_not_advance_state(tmp_path):
    from modules.retargeting.mimic_backend import create_retargeter
    retarget = create_retargeter('joint_angle', model_dir=tmp_path)
    retarget(POINTS[0])
    for bad in [np.zeros((20,3)), np.full((21,3), np.nan), np.zeros((21,3))]:
        with pytest.raises(ValueError):
            retarget(bad)
    with pytest.raises(ValueError):
        create_retargeter('geort', model_dir=tmp_path)


def test_sequence_records_methods_times_and_unmodified_human_points(tmp_path):
    from modules.retargeting.mimic_backend import retarget_sequence
    result = retarget_sequence(POINTS, method='joint_angle', fps=24, model_dir=tmp_path)
    np.testing.assert_array_equal(result['human_data'], POINTS)
    meta = result['meta_data']
    assert meta['fps'] == 24
    assert meta['retargeting_type'] == 'MIMIC_JOINT_ANGLE'
    assert len(meta['solve_time_ms']) == 3
    assert np.all(np.array(meta['solve_time_ms']) > 0)
    assert meta['upstream_revision']
    assert 'uncalibrated' in meta['landmark_definition']
    assert np.linalg.norm(meta['tip_offsets_m']['thumb']) > .04


@pytest.mark.parametrize('method', ['hybrid','keyvector','dexpilot'])
def test_gaia_optimizer_budget_allows_reference_frames_to_converge(method,tmp_path):
    from modules.retargeting.mimic_backend import create_retargeter
    retarget = create_retargeter(method,model_dir=tmp_path,strict=True)
    for point in POINTS:
        retarget(point)
        assert retarget.last_info['solver_success']


def test_palm_alignment_does_not_rotate_fingers_when_only_thumb_root_moves(tmp_path):
    """Thumb proportions must not determine the rigid frame of the whole palm."""
    from modules.retargeting.mimic_backend import create_retargeter
    retarget = create_retargeter('keyvector',model_dir=tmp_path,smooth=1)
    first = retarget(POINTS[0])
    changed = POINTS[0].copy()
    changed[1,0] += .02
    retarget.reset()
    # All wrist/tip vectors remain identical; only thumb-root geometry changes.
    np.testing.assert_allclose(retarget(changed),first,atol=2e-5)
