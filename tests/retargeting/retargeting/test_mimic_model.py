from modules.common.paths import ROOT, DEX_SOURCE_ROOT
"""Catch kinematic/ordering errors in the Gaia-to-MuJoCo conversion.

gaia_pinocchio_reference.npz was computed directly by RobotWrapper/Pinocchio
from the original Gaia URDF, independently of this converter (three poses).
"""
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pytest

URDF = ROOT / 'resources/robots/hands/gaia_hand/gaiahand20_right.urdf'


def test_model_has_independent_controls_and_four_couplings(tmp_path):
    from modules.retargeting.mimic_model import build_gaia_mjcf
    path = build_gaia_mjcf(URDF, tmp_path)
    root = ET.parse(path).getroot()
    assert len(root.findall('.//joint[@type="hinge"]')) == 20
    assert len(root.findall('./actuator/*')) == 16
    assert len(root.findall('./equality/joint')) == 4
    assert root.find('.//body[@name="arm_attachment"]') is not None
    for f in ['index', 'middle', 'ring', 'little']:
        equality = root.find(f'./equality/joint[@joint1="right_{f}_joint_4"]')
        assert equality.attrib['joint2'] == f'right_{f}_joint_3'
        np.testing.assert_allclose(np.fromstring(equality.attrib['polycoef'], sep=' '), [0,1,0,0,0])


def test_mujoco_fk_matches_pinocchio_at_three_poses(tmp_path):
    mujoco = pytest.importorskip('mujoco')
    from modules.retargeting.mimic_model import build_gaia_mjcf
    model = mujoco.MjModel.from_xml_path(str(build_gaia_mjcf(URDF, tmp_path)))
    data = mujoco.MjData(model)
    reference = np.load(Path(__file__).with_name('gaia_pinocchio_reference.npz'))
    for qpos, poses in zip(reference['qpos'], reference['poses']):
        for name, value in zip(reference['joint_names'], qpos):
            data.qpos[model.joint(str(name)).qposadr[0]] = value
        mujoco.mj_forward(model, data)
        for name, pose in zip(reference['link_names'], poses):
            body = data.body(str(name))
            np.testing.assert_allclose(body.xpos, pose[:3,3], atol=1e-9)
            np.testing.assert_allclose(body.xmat.reshape(3,3), pose[:3,:3], atol=1e-8)


def test_upstream_hand_map_and_fk(tmp_path):
    pytest.importorskip('mujoco')
    from modules.retargeting.mimic_backend import load_upstream
    load_upstream()
    from modules.retargeting.mimic_model import build_gaia_mjcf, create_gaia_hand
    build_gaia_mjcf(URDF, tmp_path)
    hand = create_gaia_hand(tmp_path)
    assert hand.joint_map.shape == (20,16)
    ctrl = np.linspace(.05,.3,16)
    qpos = hand.joint_map @ ctrl
    names = hand.get_qpos_joint_names()
    for f in ['index','middle','ring','little']:
        assert qpos[names.index(f'right_{f}_joint_4')] == qpos[names.index(f'right_{f}_joint_3')]
    landmarks = hand.get_landmarks(ctrl)
    mjx = hand.mjx_fk_body_positions(ctrl[None], joint_space='ctrl')
    for landmark, position in landmarks.items():
        name = hand._landmark_config[landmark].name
        np.testing.assert_allclose(mjx[name][0], position, atol=2e-7)


def test_fingertip_landmark_observes_thumb_distal_joint(tmp_path):
    """A tip at joint_4's origin cannot constrain thumb joint_4 at all."""
    pytest.importorskip('mujoco')
    from modules.retargeting.mimic_backend import load_upstream
    load_upstream()
    from modules.retargeting.mimic_model import build_gaia_mjcf, create_gaia_hand
    from mimic_retargeter_lab.types import HandLandmark
    build_gaia_mjcf(URDF, tmp_path)
    hand = create_gaia_hand(tmp_path)
    q = np.zeros(16)
    before = hand.get_landmarks(q)
    q[hand.get_actuated_joint_names().index('right_thumb_joint_4')] = .2
    after = hand.get_landmarks(q)
    assert np.linalg.norm(after[HandLandmark.THUMB_TIP] - before[HandLandmark.THUMB_TIP]) > .005
    # The DP base is the distal joint itself, so its position stays fixed.
    np.testing.assert_allclose(after[HandLandmark.THUMB_DP], before[HandLandmark.THUMB_DP], atol=1e-9)
    assert np.linalg.norm(after[HandLandmark.THUMB_TIP] - after[HandLandmark.THUMB_DP]) > .04


def test_tip_sites_use_distal_mesh_proxy_and_mjx_rotates_them(tmp_path):
    pytest.importorskip('mujoco')
    from modules.retargeting.mimic_backend import load_upstream
    load_upstream()
    from modules.retargeting.mimic_model import build_gaia_mjcf, create_gaia_hand
    from mimic_retargeter_lab.types import HandLandmark
    build_gaia_mjcf(URDF, tmp_path)
    hand = create_gaia_hand(tmp_path)
    q = hand.get_neutral_ctrl_pose()
    cpu = hand.get_landmarks(q)
    mjx = hand.mjx_fk_body_positions(q[None], joint_space='ctrl')
    for finger in ['THUMB','INDEX','MIDDLE','RING','PINKY']:
        tip = HandLandmark[f'{finger}_TIP']
        distal = HandLandmark[f'{finger}_DP']
        assert hand._landmark_config[tip].object_type == 'site'
        assert hand._landmark_config[distal].name.endswith('_link_4')
        np.testing.assert_allclose(mjx[hand._landmark_config[tip].name][0], cpu[tip], atol=2e-7)


def test_relative_model_directory_can_be_loaded(tmp_path, monkeypatch):
    pytest.importorskip('mujoco')
    from modules.retargeting.mimic_backend import load_upstream
    load_upstream()
    from modules.retargeting.mimic_model import build_gaia_mjcf, create_gaia_hand
    monkeypatch.chdir(tmp_path)
    build_gaia_mjcf(URDF, Path('model'))
    hand = create_gaia_hand(Path('model'))
    assert len(hand.get_landmarks(np.zeros(16))) >= 16
