from modules.common.paths import ROOT, DEX_SOURCE_ROOT
"""CLI boundary tests: help, output safety and real worker execution."""
from pathlib import Path
import os
import subprocess
import sys

import numpy as np
import pytest



@pytest.mark.parametrize('script', ['retarget_mimic_gaia.py','compare_mimic_gaia.py'])
def test_help_works_outside_checkout(script, tmp_path):
    result = subprocess.run([sys.executable,str(ROOT/'modules/retargeting'/script),'--help'],
                            cwd=tmp_path, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert 'usage:' in result.stdout


def test_worker_retargets_npz_without_graphics(tmp_path):
    pytest.importorskip('mujoco')
    points = np.load(Path(__file__).with_name('mano_keypoints_reference.npz'))['human_data']
    source = tmp_path/'points.npz'
    np.savez(source, human_data=points, fps=24)
    result = subprocess.run([
        sys.executable, str(ROOT/'modules/retargeting/retarget_mimic_gaia.py'),
        '--input-path',str(source),'--methods','joint_angle','--output-dir',str(tmp_path/'results'),
    ],text=True,capture_output=True, env={**os.environ,'PYTHONNOUSERSITE':'1'})
    assert result.returncode == 0, result.stderr
    from modules.common.trajectory_io import load_trajectory
    output = load_trajectory(tmp_path/'results/joint_angle.pkl', require_robot=True)
    assert output['data'].shape == (3,20)
    assert output['meta_data']['fps'] == 24


def test_worker_rejects_source_overwrite(tmp_path):
    pytest.importorskip('mujoco')
    from modules.common.trajectory_io import save_trajectory
    points = np.load(Path(__file__).with_name('mano_keypoints_reference.npz'))['human_data']
    source = tmp_path/'joint_angle.pkl'
    save_trajectory(source,points,dict(fps=24))
    original = source.read_bytes()
    result = subprocess.run([
        sys.executable,str(ROOT/'modules/retargeting/retarget_mimic_gaia.py'),
        '--input-path',str(source),'--methods','joint_angle','--output-dir',str(tmp_path),
    ],text=True,capture_output=True)
    assert result.returncode != 0
    assert source.read_bytes() == original
