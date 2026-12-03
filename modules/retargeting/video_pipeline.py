"""Shared video detection and offline retargeting; rendering stays in CLI scripts."""

# Keep direct-file execution independent of the current working directory.
if __package__ in (None, ""):
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))

from modules.common.paths import add_dependency
add_dependency('dex')

from modules.common.paths import HAND_URDF_DIR, resolve_resource_path


from pathlib import Path

import cv2
import numpy as np
import tqdm


from dex_retargeting.constants import (  # noqa: E402 (standalone script path setup)
    HandType,
    RetargetingType as RetargetingType,
    RobotName as RobotName,
    get_default_config_path,
)
from modules.common.trajectory_io import normalize_trajectory, save_trajectory  # noqa: E402 (standalone script path setup)


def build_default_retargeting(robot_name, retargeting_type, hand_type):
    from dex_retargeting.retargeting_config import RetargetingConfig

    config_path = get_default_config_path(robot_name, retargeting_type, hand_type)
    if not config_path.is_file():
        raise FileNotFoundError(
            f"No configuration for {robot_name.name}/{hand_type.name}/{retargeting_type.name}: {config_path}"
        )
    RetargetingConfig.set_default_urdf_dir(str(HAND_URDF_DIR))
    return RetargetingConfig.load_from_file(config_path).build(), config_path


def compute_retargeting_ref_value(retargeting, joint_pos, position_scale=1.4):
    """Extract configured points/vectors; scale only wrist-relative position targets."""
    if not np.isfinite(position_scale) or position_scale <= 0:
        raise ValueError("position_scale must be finite and positive")
    indices = retargeting.optimizer.target_link_human_indices
    if retargeting.optimizer.retargeting_type == "POSITION":
        wrist = joint_pos[0]
        return wrist + position_scale * (joint_pos[indices, :] - wrist)
    origin_indices, task_indices = indices
    return joint_pos[task_indices, :] - joint_pos[origin_indices, :]


def _robot_metadata(retargeting, config_path, position_scale):
    names = list(retargeting.optimizer.robot.dof_joint_names)
    return dict(
        config_path=str(config_path),
        joint_names=names,
        dof=len(names),
        retargeting_type=retargeting.optimizer.retargeting_type,
        position_scale=position_scale,
    )


def retarget_trajectory(trajectory, retargeting, config_path, position_scale=1.4):
    """Retarget existing human samples without running MediaPipe again."""
    result = normalize_trajectory(trajectory, require_human=True)
    result["data"] = np.asarray(
        [
            retargeting.retarget(
                compute_retargeting_ref_value(retargeting, joints, position_scale)
            )
            for joints in tqdm.tqdm(result["human_data"], desc="Retargeting")
        ]
    )
    result["meta_data"].update(
        _robot_metadata(retargeting, config_path, position_scale)
    )
    return normalize_trajectory(result, require_robot=True)


def make_video_writer(cap, output_video_path):
    """Open a writer matching the input video, failing before frame processing."""
    if output_video_path is None:
        return None
    path = Path(output_video_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not np.isfinite(fps) or fps <= 0:
        fps = 30.0
    size = (
        int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
        int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
    )
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    if not writer.isOpened():
        writer.release()
        raise OSError(f"Could not open output video: {path}")
    return writer


def draw_no_hand(frame):
    cv2.putText(
        frame,
        "NO HAND",
        (24, 48),
        cv2.FONT_HERSHEY_SIMPLEX,
        1.2,
        (0, 0, 255),
        3,
        cv2.LINE_AA,
    )
    return frame


def process_video(
    video_path,
    output_path,
    hand_type,
    *,
    retargeting=None,
    config_path=None,
    output_video_path=None,
    selfie=False,
    position_scale=1.4,
    max_frames=None,
    overlay=None,
    detector=None,
):
    """Detect a video once and optionally retarget/annotate it, preserving timing.

    ``overlay(frame, retargeting, qpos, landmarks_2d, detector)`` optionally adds
    robot debugging graphics after the human skeleton has been drawn.
    """
    video_path = resolve_resource_path(video_path)
    outputs = [Path(output_path).expanduser()]
    if output_video_path is not None:
        outputs.append(Path(output_video_path).expanduser())
    if any(path.resolve() == video_path.resolve() for path in outputs):
        raise ValueError("An output path cannot overwrite the input video")
    if len({path.resolve() for path in outputs}) != len(outputs):
        raise ValueError("Pickle and visual video require different output paths")
    if max_frames is not None and max_frames <= 0:
        raise ValueError("max_frames must be positive")
    if not np.isfinite(position_scale) or position_scale <= 0:
        raise ValueError("position_scale must be finite and positive")
    cap = cv2.VideoCapture(str(video_path))
    writer = None
    owns_detector = detector is None
    human_data, robot_data, frame_indices = [], [], []
    frame_count = 0
    try:
        if not cap.isOpened():
            raise FileNotFoundError(f"Could not open input video: {video_path}")
        if detector is None:
            from modules.common.single_hand_detector import SingleHandDetector

            detector = SingleHandDetector(
                hand_type="Right" if hand_type is HandType.right else "Left",
                selfie=selfie,
            )
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not np.isfinite(fps) or fps <= 0:
            fps = 30.0
        writer = make_video_writer(cap, output_video_path)
        length = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if max_frames is not None:
            length = min(length, max_frames)
        with tqdm.tqdm(total=length, desc="Detecting") as progress:
            while max_frames is None or frame_count < max_frames:
                success, frame = cap.read()
                if not success:
                    break
                num_box, joint_pos, keypoint_2d, _ = detector.detect(frame[..., ::-1])
                if num_box > 0:
                    human_data.append(np.asarray(joint_pos).copy())
                    frame_indices.append(frame_count)
                    if retargeting is not None:
                        ref_value = compute_retargeting_ref_value(
                            retargeting, joint_pos, position_scale
                        )
                        robot_data.append(retargeting.retarget(ref_value).copy())
                    if writer is not None:
                        frame = detector.draw_skeleton_on_image(frame, keypoint_2d)
                        if overlay is not None and retargeting is not None:
                            frame = overlay(
                                frame,
                                retargeting,
                                robot_data[-1],
                                keypoint_2d,
                                detector,
                            )
                elif writer is not None:
                    frame = draw_no_hand(frame)
                if writer is not None:
                    writer.write(frame)
                frame_count += 1
                progress.update(1)
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        if owns_detector and detector is not None:
            hand_detector = getattr(detector, "hand_detector", None)
            if hand_detector is not None:
                hand_detector.close()
    if not human_data:
        raise RuntimeError(
            "No hand landmarks were detected. Try another --hand-type or use --selfie for mirrored/selfie video."
        )
    meta_data = dict(
        fps=fps,
        frame_indices=frame_indices,
        source_frame_count=frame_count,
        hand_type=hand_type.name,
        source_video=str(video_path.resolve()),
        coordinate_system="wrist-local MANO-oriented, meters",
        selfie=selfie,
    )
    if retargeting is not None:
        meta_data.update(_robot_metadata(retargeting, config_path, position_scale))
    result = save_trajectory(
        output_path,
        human_data,
        meta_data,
        data=robot_data if retargeting is not None else None,
    )
    print(f"Saved trajectory: {Path(output_path).expanduser()}")
    if output_video_path is not None:
        print(f"Saved visual video: {Path(output_video_path).expanduser()}")
    return result
