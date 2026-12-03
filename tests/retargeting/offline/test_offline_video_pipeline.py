from modules.common.paths import ROOT, DEX_SOURCE_ROOT
"""Behavior checks for the shared offline workflow, without camera/GPU access."""

import importlib
import pickle
import sys
from types import SimpleNamespace

import cv2
import numpy as np
import pytest


MODULES = {
    "trajectory_io": "modules.common.trajectory_io",
    "video_pipeline": "modules.retargeting.video_pipeline",
    "retarget_from_pickle": "modules.retargeting.retarget_from_pickle",
    "render_robot_hand": "modules.visualization.robot_render",
}


def module(name):
    return importlib.import_module(MODULES[name])


def dump(path, value):
    with path.open("wb") as stream:
        pickle.dump(value, stream)
    return path


@pytest.mark.parametrize("kind", ["raw", "human_joint", "human_data"])
def test_loads_old_human_trajectory_formats(tmp_path, kind):
    joints = np.zeros((2, 21, 3))
    joints[1, 4] = [0.01, 0.02, 0.03]
    payload = joints if kind == "raw" else {kind: joints}
    result = module("trajectory_io").load_trajectory(
        dump(tmp_path / "old.pkl", payload), require_human=True
    )
    np.testing.assert_array_equal(result["human_data"], joints)
    assert module("trajectory_io").trajectory_fps(result["meta_data"]) == 30.0


def test_rejects_misaligned_robot_and_human_samples(tmp_path):
    payload = {"data": np.zeros((1, 2)), "human_data": np.zeros((2, 21, 3))}
    with pytest.raises(ValueError, match="same number"):
        module("trajectory_io").load_trajectory(dump(tmp_path / "bad.pkl", payload))


@pytest.mark.parametrize(
    "joints", [np.zeros((0, 21, 3)), np.zeros((2, 20, 3)), np.full((1, 21, 3), np.nan)]
)
def test_rejects_empty_malformed_or_nonfinite_human_data(tmp_path, joints):
    with pytest.raises(ValueError):
        module("trajectory_io").load_trajectory(
            dump(tmp_path / "bad.pkl", joints), require_human=True
        )


def test_save_respects_directory_and_preserves_time_information(tmp_path):
    io = module("trajectory_io")
    path = tmp_path / "chosen" / "trajectory.pkl"
    io.save_trajectory(
        path,
        np.zeros((2, 21, 3)),
        {"fps": 24.0, "frame_indices": [1, 3], "source_frame_count": 5},
        data=np.zeros((2, 3)),
    )
    result = io.load_trajectory(path, require_human=True, require_robot=True)
    assert result["meta_data"]["fps"] == 24.0
    np.testing.assert_array_equal(result["meta_data"]["frame_indices"], [1, 3])
    np.testing.assert_array_equal(result["human_joint"], result["human_data"])
    np.testing.assert_array_equal(
        io.playback_indices(result["meta_data"], 2), [0, 0, 0, 1, 1]
    )


def test_old_robot_only_trajectory_still_plays_continuously(tmp_path):
    io = module("trajectory_io")
    path = dump(
        tmp_path / "robot.pkl",
        {"meta_data": {"joint_names": ["a", "b"]}, "data": [[1, 2], [3, 4]]},
    )
    result = io.load_trajectory(path, require_robot=True)
    np.testing.assert_array_equal(io.playback_indices(result["meta_data"], 2), [0, 1])


@pytest.mark.parametrize("indices", [[1, 1], [-1, 2], [0, 5], [0.1, 2]])
def test_rejects_invalid_source_frame_indices(tmp_path, indices):
    payload = {
        "human_data": np.zeros((2, 21, 3)),
        "meta_data": {"frame_indices": indices, "source_frame_count": 5},
    }
    with pytest.raises(ValueError, match="frame_indices"):
        module("trajectory_io").load_trajectory(dump(tmp_path / "bad.pkl", payload))


def test_position_scale_is_relative_to_wrist_and_vectors_are_unscaled():
    pipeline = module("video_pipeline")
    joints = np.zeros((21, 3))
    joints[0] = [1, 2, 3]
    joints[4] = [2, 4, 6]
    optimizer = SimpleNamespace(
        retargeting_type="POSITION", target_link_human_indices=np.array([4])
    )
    retargeting = SimpleNamespace(optimizer=optimizer)
    np.testing.assert_allclose(
        pipeline.compute_retargeting_ref_value(retargeting, joints, position_scale=2.0),
        [[3, 6, 9]],
    )
    optimizer.retargeting_type = "VECTOR"
    optimizer.target_link_human_indices = np.array([[0], [4]])
    np.testing.assert_allclose(
        pipeline.compute_retargeting_ref_value(retargeting, joints, position_scale=2.0),
        [[1, 2, 3]],
    )


@pytest.fixture
def short_video(tmp_path):
    path = tmp_path / "input.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 24.0, (64, 48))
    assert writer.isOpened(), "OpenCV MP4 support is required for offline video tests"
    for i in range(4):
        writer.write(np.full((48, 64, 3), i * 30, dtype=np.uint8))
    writer.release()
    return path


class ControlledDetector:
    """Replace only MediaPipe inference; keep real video decoding/encoding."""

    def __init__(self, found=(True, False, True, True)):
        self.found = iter(found)

    def detect(self, rgb):
        if not next(self.found):
            return 0, None, None, None
        return 1, np.ones((21, 3), dtype=float) * 0.01, None, np.eye(3)

    def draw_skeleton_on_image(self, frame, keypoints):
        return frame


def test_video_detection_keeps_source_timing_and_full_visual_video(
    short_video, tmp_path
):
    pipeline = module("video_pipeline")
    output = tmp_path / "chosen" / "human.pkl"
    visual = tmp_path / "chosen" / "visual.mp4"
    pipeline.process_video(
        short_video,
        output,
        pipeline.HandType.left,
        output_video_path=visual,
        detector=ControlledDetector(),
    )
    result = module("trajectory_io").load_trajectory(output, require_human=True)
    assert result["human_data"].shape == (3, 21, 3)
    assert result["meta_data"]["hand_type"] == "left"
    assert result["meta_data"]["fps"] == 24.0
    assert result["meta_data"]["source_frame_count"] == 4
    np.testing.assert_array_equal(result["meta_data"]["frame_indices"], [0, 2, 3])
    cap = cv2.VideoCapture(str(visual))
    try:
        assert cap.isOpened()
        assert cap.get(cv2.CAP_PROP_FRAME_COUNT) == 4
    finally:
        cap.release()


def test_left_hand_and_selfie_reach_detector(short_video, tmp_path, monkeypatch):
    pipeline = module("video_pipeline")

    def detector_factory(hand_type, selfie):
        # A wrong side would produce no detections and therefore no trajectory.
        return ControlledDetector((hand_type == "Left" and selfie,) * 4)

    monkeypatch.setitem(
        sys.modules,
        "modules.common.single_hand_detector",
        SimpleNamespace(SingleHandDetector=detector_factory),
    )
    pipeline.process_video(
        short_video, tmp_path / "left.pkl", pipeline.HandType.left, selfie=True
    )
    assert module("trajectory_io").load_trajectory(tmp_path / "left.pkl")[
        "human_data"
    ].shape == (4, 21, 3)


def test_empty_detection_releases_capture_and_does_not_save_pickle(
    short_video, tmp_path, monkeypatch
):
    pipeline = module("video_pipeline")
    actual_capture = cv2.VideoCapture
    captures = []

    def track_capture(path):
        cap = actual_capture(path)
        captures.append(cap)
        return cap

    monkeypatch.setattr(pipeline.cv2, "VideoCapture", track_capture)
    output = tmp_path / "empty.pkl"
    with pytest.raises(RuntimeError, match="No hand landmarks"):
        pipeline.process_video(
            short_video,
            output,
            pipeline.HandType.right,
            detector=ControlledDetector((False,) * 4),
        )
    assert not output.exists()
    assert not captures[0].isOpened()


def test_max_frames_limits_saved_time_span(short_video, tmp_path):
    pipeline = module("video_pipeline")
    result = pipeline.process_video(
        short_video,
        tmp_path / "limited.pkl",
        pipeline.HandType.right,
        max_frames=2,
        detector=ControlledDetector(),
    )
    assert result["meta_data"]["source_frame_count"] == 2
    np.testing.assert_array_equal(result["meta_data"]["frame_indices"], [0])


def test_refuses_to_overwrite_input_video(short_video):
    pipeline = module("video_pipeline")
    with pytest.raises(ValueError, match="input"):
        pipeline.process_video(
            short_video,
            short_video,
            pipeline.HandType.right,
            detector=ControlledDetector(),
        )


def test_offline_retargeting_preserves_detected_frames_and_metadata(tmp_path):
    pipeline = module("video_pipeline")
    retargeting, config_path = pipeline.build_default_retargeting(
        pipeline.RobotName.gaia,
        pipeline.RetargetingType.vector,
        pipeline.HandType.right,
    )
    joints = np.zeros((2, 21, 3))
    joints[:, [4, 8, 12, 16, 20], 0] = 0.1
    source = {
        "human_data": joints,
        "meta_data": {"fps": 24.0, "frame_indices": [0, 2], "source_frame_count": 4},
    }
    result = pipeline.retarget_trajectory(source, retargeting, config_path)
    assert np.asarray(result["data"]).shape == (2, retargeting.optimizer.robot.dof)
    assert np.all(np.isfinite(result["data"]))
    assert result["meta_data"]["joint_names"] == retargeting.joint_names
    assert result["meta_data"]["fps"] == 24.0
    np.testing.assert_array_equal(result["meta_data"]["frame_indices"], [0, 2])




def test_offline_cli_protects_its_human_source(tmp_path):
    pipeline = module("video_pipeline")
    source = dump(tmp_path / "human.pkl", np.zeros((1, 21, 3)))
    original = source.read_bytes()
    with pytest.raises(ValueError, match="input"):
        module("retarget_from_pickle").main(
            str(source), str(source), pipeline.RobotName.gaia
        )
    assert source.read_bytes() == original




def test_processing_exception_closes_owned_detector_capture_and_writer(
    short_video, tmp_path, monkeypatch
):
    pipeline = module("video_pipeline")
    captures, writers, closed = [], [], []
    real_capture, real_writer = cv2.VideoCapture, cv2.VideoWriter

    def open_capture(*args):
        cap = real_capture(*args)
        captures.append(cap)
        return cap

    def open_writer(*args):
        writer = real_writer(*args)
        writers.append(writer)
        return writer

    class BrokenDetector:
        def __init__(self, **kwargs):
            self.hand_detector = SimpleNamespace(close=lambda: closed.append(True))

        def detect(self, rgb):
            raise RuntimeError("inference failed")

    monkeypatch.setattr(pipeline.cv2, "VideoCapture", open_capture)
    monkeypatch.setattr(pipeline.cv2, "VideoWriter", open_writer)
    monkeypatch.setitem(
        sys.modules,
        "modules.common.single_hand_detector",
        SimpleNamespace(SingleHandDetector=BrokenDetector),
    )
    output = tmp_path / "failed.pkl"
    with pytest.raises(RuntimeError, match="inference failed"):
        pipeline.process_video(
            short_video,
            output,
            pipeline.HandType.right,
            output_video_path=tmp_path / "failed.mp4",
        )
    assert not output.exists()
    assert not captures[0].isOpened()
    assert not writers[0].isOpened()
    assert closed == [True]
