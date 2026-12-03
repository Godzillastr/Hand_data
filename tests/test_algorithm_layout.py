import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

def test_canonical_motion_numeric_contract():
    import numpy as np
    from modules.mano.motion import validate_motion
    from modules.common.trajectory_io import trajectory_fps
    motion = validate_motion({'poses': np.zeros((3, 48)), 'betas': np.arange(10), 'fps': 60})
    assert motion['betas'].shape == (3, 10)
    np.testing.assert_array_equal(motion['frame_indices'], [0, 1, 2])
    assert trajectory_fps({'fps': 60}) == 60


def test_workflow_help_outside_workspace():
    for relative in ('workflow/mano/process.py',
                     'workflow/retargeting/run.py', 'workflow/retargeting/compare.py'):
        result = subprocess.run([sys.executable, str(ROOT / relative), '--help'], cwd='/tmp', capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert 'usage:' in result.stdout


def test_canonical_import_outside_workspace():
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    result = subprocess.run([sys.executable, '-c',
        'from modules.mano.motion import validate_motion; '
        'from modules.retargeting.mimic_model import build_gaia_mjcf; '
        'from modules.common.trajectory_io import trajectory_fps; '
        'assert trajectory_fps({}) == 30'], cwd='/tmp', env=env,
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_retargeting_business_boundary_and_keypoint_help():
    from modules.retargeting.position import retarget_motion
    assert retarget_motion.__module__ == 'modules.retargeting.position'
    result = subprocess.run([sys.executable, str(ROOT / 'workflow/retargeting/run.py'),
        '--source', 'keypoints', '--help'], cwd='/tmp', capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert '--retargeting-type' in result.stdout


def test_process_checks_actual_numpy_output_before_loading(tmp_path, monkeypatch):
    import pytest
    from modules.mano import motion, process
    for filename in ('motion.npz', 'model.npz'):
        protected = tmp_path / filename
        protected.write_bytes(b'original bytes')
        monkeypatch.setattr(motion, 'load_motion', lambda path: {})
        monkeypatch.setattr(motion, 'generate_mano_geometry', lambda *args: ({'vertices': [1]}, []))
        args = ['--input-path', str(tmp_path / 'motion.npz'), '--mano-model-path', str(tmp_path / 'model.npz'),
                '--output-path', str(protected.with_suffix(''))]
        with pytest.raises(SystemExit) as exc:
            process.main(args)
        assert exc.value.code == 2
        assert protected.read_bytes() == b'original bytes'


def test_workflows_preserve_caller_paths_at_subprocess_boundary(tmp_path):
    import json
    recorder = tmp_path / 'record-python'
    recorder.write_text('#!' + sys.executable + '\nimport json, os, sys\n'
                        'from pathlib import Path\n'
                        'Path(os.environ["HAND_LAUNCH_CAPTURE"]).write_text(json.dumps({"args":sys.argv[1:], "cwd":os.getcwd()}))\n')
    recorder.chmod(0o755)
    capture = tmp_path / 'launch.json'
    env = dict(os.environ, HAND_LAUNCH_CAPTURE=str(capture))
    cases = [
        ('workflow/capture/glove.py', ['--output=glove-recordings']),
        ('workflow/capture/mocap.py', ['--output', 'mocap-recordings']),
        ('workflow/capture/combined.py', ['--output=combined-recordings']),
        ('workflow/mano/process.py', ['--input-path', 'motion.npz', '--mano-model-path=model.npz', '--output-path', 'geometry.npz']),
        ('workflow/retargeting/run.py', ['--source', 'keypoints', '--human-joint-path=human.pkl', '--output-path', 'robot.pkl']),
        ('workflow/retargeting/fzmotion_gaia_ako.py', ['--session=session', '--output', 'results', '--save-preview=preview.png']),
        ('workflow/retargeting/fzmotion_gaia_compare.py', ['--session=session', '--output', 'results', '--dex-python', 'runtime/bin/python']),
        ('workflow/retargeting/fzmotion_gaia_sync.py', ['--output=trajectory', '--log-dir', 'logs', '--hardware-python', 'runtime/bin/python']),
        ('workflow/retargeting/run.py', ['--input-path=motion.npz', '--interhand-data-path', 'metadata.json', '--output-video-path=movie.mp4']),
        ('workflow/retargeting/compare.py', ['--input-path', 'motion.npz', '--mano-model-path=model.npz', '--output-dir=results', '--mimic-python', 'runtime/bin/python']),
    ]
    for workflow, arguments in cases:
        result = subprocess.run([sys.executable, str(ROOT / workflow), '--python', str(recorder), *arguments],
                                cwd=tmp_path, env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        recorded = json.loads(capture.read_text())
        assert recorded['cwd'] == str(ROOT)
        forwarded = recorded['args'][2:]
        for index, argument in enumerate(arguments):
            option, equal, value = argument.partition('=')
            if option not in ('--source',) and option.startswith('--'):
                value = value if equal else arguments[index + 1]
                expected = str(tmp_path / value)
                assert (option + '=' + expected in forwarded if equal else
                        forwarded[forwarded.index(option) + 1] == expected), forwarded


def test_runtime_override_keeps_interpreter_symlink(tmp_path, monkeypatch):
    from workflow import _runner
    python = tmp_path / 'venv-python'
    python.symlink_to(sys.executable)
    seen = []
    monkeypatch.setattr(_runner.subprocess, 'call', lambda command, **kw: seen.append(command) or 0)
    monkeypatch.chdir(tmp_path)
    assert _runner.run_module('modules.mano.process', [], 'mano', 'venv-python') == 0
    assert seen[0][0] == str(python)


def test_paths_import_without_a_video_extraction_backend():
    """Optional/removed extraction backends must not break the remaining modules."""
    import json
    runtime = json.loads((ROOT / 'config/runtime.json').read_text())
    runtime['paths'].pop('hawor', None)
    code = '''
import json
from pathlib import Path
from unittest.mock import patch
runtime = json.loads(__import__('sys').argv[1])
original = Path.read_text
def read(path, *args, **kwargs):
    if path.name == 'runtime.json':
        return json.dumps(runtime)
    return original(path, *args, **kwargs)
with patch.object(Path, 'read_text', read):
    from modules.common.paths import SDK_ROOT, DEX_SOURCE_ROOT
    from modules.mano.motion import validate_motion
    assert SDK_ROOT.is_dir() and DEX_SOURCE_ROOT.is_dir()
'''
    result = subprocess.run([sys.executable, '-c', code, json.dumps(runtime)],
                            cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
