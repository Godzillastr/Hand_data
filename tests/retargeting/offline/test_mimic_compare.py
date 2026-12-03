from modules.common.paths import ROOT, DEX_SOURCE_ROOT, runtime_python
"""The front end must launch the venv interpreter without resolving its symlink."""
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest



@pytest.mark.skipif(not os.environ.get('MANO_MODEL_PATH') or not
                    runtime_python('mimic').is_file(),
                    reason='local MANO model and optional mimic runtime required')
def test_comparison_uses_isolated_runtime_and_exports_trajectory(tmp_path):
    from modules.mano.motion import save_motion
    from modules.common.trajectory_io import load_trajectory
    source = tmp_path/'motion.npz'
    save_motion(source,dict(poses=np.zeros((3,48)),fps=24))
    result = subprocess.run([
        sys.executable,str(ROOT/'modules/retargeting/compare_mimic_gaia.py'),
        '--input-path',str(source),'--mano-model-path',os.environ['MANO_MODEL_PATH'],
        '--methods','joint_angle','--no-render','--output-dir',str(tmp_path/'results'),
    ],text=True,capture_output=True)
    assert result.returncode == 0, result.stderr
    trajectory = load_trajectory(tmp_path/'results/joint_angle.pkl',require_robot=True)
    assert trajectory['data'].shape == (3,20)
    assert trajectory['meta_data']['fps'] == 24
