from modules.common.paths import ROOT, DEX_SOURCE_ROOT
"""Opt-in GPU integration: a video must move both meshes at the specified rate."""

import os

import numpy as np
import pytest


@pytest.mark.skipif(
    os.environ.get('MANO_RENDER_TEST') != '1' or not os.environ.get('MANO_SEQUENCE_PATH'),
    reason='explicit GPU test and a recorded sequence required',
)
def test_video_has_synchronized_changing_human_and_robot_frames(tmp_path):
    import cv2

    from modules.mano.motion import load_motion, retarget_motion
    from modules.visualization.mano_render import render_motion

    motion = load_motion(os.environ['MANO_SEQUENCE_PATH'])
    # Subsample substantially different poses for a fast three-frame rendering test.
    selected = [0, len(motion['poses']) // 2, len(motion['poses']) - 1]
    for key in ('poses', 'betas'):
        motion[key] = motion[key][selected]
    motion['frame_indices'] = np.arange(3)
    motion['fps'] = 24
    geometry, trajectory = retarget_motion(os.environ['MANO_MODEL_PATH'], motion, smooth=1)
    output = tmp_path / 'comparison.mp4'
    render_motion(geometry, trajectory, output)
    cap = cv2.VideoCapture(str(output))
    try:
        assert cap.get(cv2.CAP_PROP_FPS) == pytest.approx(24)
        frames = []
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frames.append(frame)
    finally:
        cap.release()
    assert len(frames) == 3
    assert frames[0].shape == (650, 1000, 3)
    # Ignore text captions and check each mesh region independently.
    for left, right in [(60, 480), (530, 940)]:
        delta = np.abs(frames[0][100:570, left:right].astype(float)
                       - frames[-1][100:570, left:right].astype(float))
        assert delta.mean() > 0.5
