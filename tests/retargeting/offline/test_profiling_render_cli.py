from modules.common.paths import ROOT, DEX_SOURCE_ROOT
"""The supported replacement for missing profiling render experiments."""

import importlib.util
import pickle
import sys
from pathlib import Path

import numpy as np
import pytest


import modules.retargeting.retarget_from_pickle as retarget_from_pickle  # noqa: E402 (standalone script path setup)
from modules.common.trajectory_io import load_trajectory  # noqa: E402 (standalone script path setup)
from modules.retargeting.video_pipeline import HandType, RetargetingType, RobotName  # noqa: E402 (standalone script path setup)


@pytest.mark.parametrize("kind", [RetargetingType.vector, RetargetingType.position])
def test_saved_human_points_can_be_retargeted_without_video(tmp_path, kind):
    source = tmp_path / "human.pkl"
    joints = np.zeros((2, 21, 3))
    joints[:, [4, 8, 12, 16, 20], 0] = 0.1
    with source.open("wb") as stream:
        pickle.dump(joints, stream)
    output = tmp_path / "chosen" / "robot.pkl"
    retarget_from_pickle.main(str(source), str(output), RobotName.gaia, kind)
    result = load_trajectory(output, require_human=True, require_robot=True)
    assert result["data"].shape == (2, result["meta_data"]["dof"])
    assert np.isfinite(result["data"]).all()
    np.testing.assert_array_equal(result["human_data"], joints)


def test_offline_cli_reuses_recorded_left_handedness(tmp_path):
    source = tmp_path / "left.pkl"
    with source.open("wb") as stream:
        pickle.dump(
            {"human_joint": np.zeros((1, 21, 3)), "meta_data": {"hand_type": "left"}},
            stream,
        )
    output = tmp_path / "left_robot.pkl"
    retarget_from_pickle.main(str(source), str(output), RobotName.omnihand)
    result = load_trajectory(output, require_robot=True)
    assert result["meta_data"]["hand_type"] == "left"
    assert result["meta_data"]["config_path"].endswith("omnihand_hand_left.yml")
    assert result["data"].shape == (1, 16)
    with pytest.raises(ValueError, match="cannot drive"):
        retarget_from_pickle.main(
            str(source), str(output), RobotName.omnihand, hand_type=HandType.right
        )




