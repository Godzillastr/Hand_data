from modules.common.paths import ROOT, DEX_SOURCE_ROOT
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest


SCRIPT = ROOT / 'modules/retargeting/retarget_mano_sequence.py'


def test_help_does_not_require_a_model_or_graphics(tmp_path):
    result = subprocess.run([sys.executable, str(SCRIPT), '--help'], cwd=tmp_path,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert '--output-video-path' in result.stdout


@pytest.mark.skipif(not os.environ.get('MANO_MODEL_PATH'), reason='local model required')
def test_numerical_cli_saves_each_frame_at_source_rate_without_rendering(tmp_path):
    from modules.common.trajectory_io import load_trajectory

    source = tmp_path / 'input.npz'
    np.savez(source, poses=np.zeros((4, 48)), fps=24, flat_hand_mean=False)
    target = tmp_path / 'gaia.pkl'
    video = tmp_path / 'unused.mp4'
    result = subprocess.run([
        sys.executable, str(SCRIPT), '--input-path', str(source),
        '--mano-model-path', os.environ['MANO_MODEL_PATH'], '--no-render',
        '--max-frames', '3', '--output-path', str(target),
        '--output-video-path', str(video),
    ], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    trajectory = load_trajectory(target, require_robot=True, require_human=True)
    assert trajectory['data'].shape == (3, 20)
    assert trajectory['meta_data']['fps'] == 24
    assert not video.exists()


@pytest.mark.parametrize('flag', ['--output-path', '--output-video-path'])
def test_cli_protects_input_motion_from_overwrite(tmp_path, flag):
    source = tmp_path / 'input.npz'
    np.savez(source, poses=np.zeros((3, 48)))
    before = source.read_bytes()
    result = subprocess.run([
        sys.executable, str(SCRIPT), '--input-path', str(source), flag, str(source),
        '--no-render',
    ], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode != 0
    assert 'different' in result.stderr
    assert source.read_bytes() == before
