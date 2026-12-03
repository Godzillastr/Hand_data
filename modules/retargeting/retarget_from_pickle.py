"""Retarget a saved human keypoint trajectory without rerunning video detection."""

# Keep direct-file execution independent of the current working directory.
if __package__ in (None, ""):
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))


from typing import Optional

import tyro

from modules.common.trajectory_io import (
    load_trajectory,
    save_trajectory,
    validate_output_path,
)
from modules.retargeting.video_pipeline import (
    HandType,
    RetargetingType,
    RobotName,
    build_default_retargeting,
    retarget_trajectory,
)


def main(
    human_joint_path: str,
    output_path: str,
    robot_name: RobotName,
    retargeting_type: RetargetingType = RetargetingType.vector,
    hand_type: Optional[HandType] = None,
    position_scale: float = 1.4,
):
    """Use saved handedness by default; specify --hand-type for legacy arrays."""
    trajectory = load_trajectory(human_joint_path, require_human=True)
    validate_output_path(human_joint_path, output_path, trajectory["meta_data"])
    saved_hand = trajectory["meta_data"].get("hand_type")
    if hand_type is None:
        hand_type = HandType[saved_hand] if saved_hand else HandType.right
    elif saved_hand is not None and hand_type.name != saved_hand:
        raise ValueError(
            f"Detected {saved_hand} human data cannot drive a {hand_type.name} robot hand"
        )
    retargeting, config_path = build_default_retargeting(
        robot_name, retargeting_type, hand_type
    )
    result = retarget_trajectory(trajectory, retargeting, config_path, position_scale)
    result["meta_data"]["hand_type"] = hand_type.name
    result = save_trajectory(
        output_path, result["human_data"], result["meta_data"], result["data"]
    )
    print(f"Saved robot trajectory: {output_path}")
    return result


if __name__ == "__main__":
    tyro.cli(main)
