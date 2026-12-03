from modules.common.paths import ROOT, DEX_SOURCE_ROOT
import importlib.util
from pathlib import Path

import numpy as np
import yaml


PROJECT_ROOT = ROOT
CONSTANTS_PATH = DEX_SOURCE_ROOT / "src" / "dex_retargeting" / "constants.py"
CONFIG_ROOT = DEX_SOURCE_ROOT / "src" / "dex_retargeting" / "configs"

# OmniHand 2025 (O10) 的 10 个主动关节（被动关节为 mimic，不应出现在 target_joint_names）
RIGHT_ACTIVE_JOINTS = [
    "R_thumb_roll_joint",
    "R_thumb_abad_joint",
    "R_thumb_mcp_joint",
    "R_index_abad_joint",
    "R_index_pip_joint",
    "R_middle_pip_joint",
    "R_ring_abad_joint",
    "R_ring_pip_joint",
    "R_pinky_abad_joint",
    "R_pinky_pip_joint",
]
LEFT_ACTIVE_JOINTS = [n.replace("R_", "L_") for n in RIGHT_ACTIVE_JOINTS]


def _load_constants_module():
    spec = importlib.util.spec_from_file_location(
        "constants_under_test", CONSTANTS_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_omnihand_robot_name_is_registered():
    constants = _load_constants_module()
    assert "omnihand" in constants.RobotName.__members__
    assert constants.ROBOT_NAME_MAP[constants.RobotName.omnihand] == "omnihand_hand"


def test_omnihand_default_config_paths_exist():
    constants = _load_constants_module()
    expected = {
        (constants.RetargetingType.vector, constants.HandType.right): CONFIG_ROOT
        / "teleop"
        / "omnihand_hand_right.yml",
        (constants.RetargetingType.vector, constants.HandType.left): CONFIG_ROOT
        / "teleop"
        / "omnihand_hand_left.yml",
    }
    for (retargeting_type, hand_type), expected_path in expected.items():
        config_path = constants.get_default_config_path(
            constants.RobotName.omnihand, retargeting_type, hand_type
        )
        assert config_path == expected_path
        assert config_path.exists()


def test_omnihand_configs_point_to_existing_urdf():
    urdf_paths = [
        PROJECT_ROOT
        / "resources"
        / "robots"
        / "hands"
        / "omnihand"
        / "omnihand_right.urdf",
        PROJECT_ROOT
        / "resources"
        / "robots"
        / "hands"
        / "omnihand"
        / "omnihand_left.urdf",
    ]
    for urdf_path in urdf_paths:
        assert urdf_path.exists(), f"{urdf_path} missing"

    config_paths = [
        CONFIG_ROOT / "teleop" / "omnihand_hand_right.yml",
        CONFIG_ROOT / "teleop" / "omnihand_hand_left.yml",
    ]
    for config_path in config_paths:
        cfg = yaml.safe_load(config_path.read_text())["retargeting"]
        assert cfg["urdf_path"] in (
            "omnihand/omnihand_right.urdf",
            "omnihand/omnihand_left.urdf",
        )


def test_omnihand_config_targets_active_joints_only():
    """target_joint_names 只能包含 10 个主动关节，不能包含 mimic 被动关节。"""
    right_cfg = yaml.safe_load(
        (CONFIG_ROOT / "teleop" / "omnihand_hand_right.yml").read_text()
    )["retargeting"]
    assert right_cfg["target_joint_names"] == RIGHT_ACTIVE_JOINTS

    left_cfg = yaml.safe_load(
        (CONFIG_ROOT / "teleop" / "omnihand_hand_left.yml").read_text()
    )["retargeting"]
    assert left_cfg["target_joint_names"] == LEFT_ACTIVE_JOINTS

    # 被动关节 (mimic) 不应出现在 target_joint_names
    passive = {
        "R_thumb_pip_joint",
        "R_thumb_dip_joint",
        "R_index_dip_joint",
        "R_middle_dip_joint",
        "R_ring_dip_joint",
        "R_pinky_dip_joint",
    }
    assert set(right_cfg["target_joint_names"]).isdisjoint(passive)

    # 五个指尖
    assert right_cfg["target_task_link_names"] == [
        "R_thumb_tip",
        "R_index_tip",
        "R_middle_tip",
        "R_ring_tip",
        "R_pinky_tip",
    ]
    # 掌根基准
    assert right_cfg["target_origin_link_names"] == ["R_palm"] * 5
    # MediaPipe wrist -> fingertip
    assert right_cfg["target_link_human_indices"] == [
        [0, 0, 0, 0, 0],
        [4, 8, 12, 16, 20],
    ]


def test_omnihand_config_builds_and_retargets():
    """构建 O10 重定向器，验证 mimic 适配器正确补全 16 自由度并可完成重定向。"""
    from dex_retargeting.retargeting_config import RetargetingConfig

    robot_dir = PROJECT_ROOT / "resources" / "robots" / "hands"
    RetargetingConfig.set_default_urdf_dir(str(robot_dir))
    retargeting = RetargetingConfig.load_from_file(
        CONFIG_ROOT / "teleop" / "omnihand_hand_right.yml"
    ).build()

    # 10 个主动关节参与优化
    assert len(retargeting.optimizer.target_joint_names) == 10
    # mimic 适配器已挂载
    from dex_retargeting.kinematics_adaptor import MimicJointKinematicAdaptor

    assert isinstance(retargeting.optimizer.adaptor, MimicJointKinematicAdaptor)
    # 6 个被动关节由主动关节线性耦合补全
    assert len(retargeting.optimizer.adaptor.idx_pin2mimic) == 6

    # 张开手参考（wrist -> fingertip，米），验证重定向输出完整 16 自由度
    idx = np.array([4, 8, 12, 16, 20])
    joint_pos = np.zeros((21, 3))
    for k, (i, d) in enumerate(zip(idx, [0.058, 0.093, 0.099, 0.094, 0.082])):
        joint_pos[i] = [(k - 2) * 0.014 if k else 0.012, 0.0, d]
    ref_value = joint_pos[idx] - joint_pos[0]

    qpos = retargeting.retarget(ref_value)
    assert qpos.shape == (16,)
    assert np.all(np.isfinite(qpos))
    # 被动关节与主动关节满足 mimic 关系：pip = mcp * 1.33
    robot = retargeting.optimizer.robot
    mcp = qpos[robot.get_joint_index("R_thumb_mcp_joint")]
    pip = qpos[robot.get_joint_index("R_thumb_pip_joint")]
    assert np.isclose(pip, mcp * 1.33, atol=1e-3)
