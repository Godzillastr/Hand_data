from modules.common.paths import ROOT, DEX_SOURCE_ROOT
import importlib.util
from pathlib import Path

import yaml


PROJECT_ROOT = ROOT
CONSTANTS_PATH = DEX_SOURCE_ROOT / "src" / "dex_retargeting" / "constants.py"
CONFIG_ROOT = DEX_SOURCE_ROOT / "src" / "dex_retargeting" / "configs"


def _load_constants_module():
    spec = importlib.util.spec_from_file_location(
        "constants_under_test", CONSTANTS_PATH
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_gaia_robot_name_is_registered():
    constants = _load_constants_module()
    assert "gaia" in constants.RobotName.__members__
    assert constants.ROBOT_NAME_MAP[constants.RobotName.gaia] == "gaia_hand"


def test_gaia_default_config_paths_exist():
    constants = _load_constants_module()
    expected = {
        constants.RetargetingType.position: CONFIG_ROOT
        / "offline"
        / "gaia_hand_right.yml",
        constants.RetargetingType.vector: CONFIG_ROOT
        / "teleop"
        / "gaia_hand_right.yml",
        constants.RetargetingType.dexpilot: CONFIG_ROOT
        / "teleop"
        / "gaia_hand_right_dexpilot.yml",
    }
    for retargeting_type, expected_path in expected.items():
        config_path = constants.get_default_config_path(
            constants.RobotName.gaia, retargeting_type, constants.HandType.right
        )
        assert config_path == expected_path
        assert config_path.exists()


def test_gaia_configs_point_to_existing_urdf_and_links():
    urdf_path = (
        PROJECT_ROOT
        / "resources"
        / "robots"
        / "hands"
        / "gaia_hand"
        / "gaiahand20_right.urdf"
    )
    assert urdf_path.exists()

    config_paths = [
        CONFIG_ROOT / "offline" / "gaia_hand_right.yml",
        CONFIG_ROOT / "teleop" / "gaia_hand_right.yml",
        CONFIG_ROOT / "teleop" / "gaia_hand_right_dexpilot.yml",
    ]
    for config_path in config_paths:
        cfg = yaml.safe_load(config_path.read_text())["retargeting"]
        assert cfg["urdf_path"] == "gaia_hand/gaiahand20_right.urdf"

    vector_cfg = yaml.safe_load(
        (CONFIG_ROOT / "teleop" / "gaia_hand_right.yml").read_text()
    )["retargeting"]
    assert vector_cfg["target_task_link_names"] == [
        "right_thumb_link_4",
        "right_index_link_4",
        "right_middle_link_4",
        "right_ring_link_4",
        "right_little_link_4",
    ]

    position_cfg = yaml.safe_load(
        (CONFIG_ROOT / "offline" / "gaia_hand_right.yml").read_text()
    )["retargeting"]
    assert position_cfg["target_link_names"] == vector_cfg["target_task_link_names"]
