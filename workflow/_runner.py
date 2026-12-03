"""Run a business module with its configured interpreter, preserving exit codes."""

from pathlib import Path
import subprocess

from modules.common.paths import ROOT, runtime_python


# Only these business CLIs define these arguments as filesystem paths. Resolve
# explicit values in the caller directory before launching from the root; leave
# defaults to the business parser. absolute() preserves interpreter symlinks.
_PATH_OPTIONS = {
    'modules.retargeting.prepare_rm65_replay': {'--session', '--output'},
    'modules.retargeting.rm65_recording': {'--session', '--calibration', '--model', '--output', '--save-preview'},
    'modules.common.capture': {'--output'},
    'modules.mano.process': {'--input-path', '--mano-model-path', '--output-path'},
    'modules.retargeting.retarget_mano_sequence': {
        '--input-path', '--mano-model-path', '--interhand-data-path',
        '--output-path', '--output-video-path'},
    'modules.retargeting.keypoints': {
        '--input-path', '--human-joint-path', '--output-path'},
    'modules.retargeting.fzmotion_gaia': {'--session', '--output', '--save-preview'},
    'modules.retargeting.fzmotion_comparison': {'--session', '--output', '--dex-python'},
    'modules.retargeting.gaia_sync': {'--output', '--hardware-python', '--log-dir'},
    'workflow.retargeting.fzmotion_gaia_sync': {'--output', '--hardware-python', '--log-dir', '--python'},
    'modules.retargeting.compare_mimic_gaia': {
        '--input-path', '--mano-model-path', '--output-dir', '--mimic-python'},
    'modules.vision.pose_image': {'--input', '--output', '--model'},
}


def _caller_path_args(module, args):
    options = _PATH_OPTIONS.get(module, set())
    result = []
    expect_path = False
    for argument in map(str, args):
        if expect_path:
            result.append(str(Path(argument).expanduser().absolute()))
            expect_path = False
            continue
        option, equal, value = argument.partition('=')
        if option in options:
            if equal:
                argument = option + '=' + str(Path(value).expanduser().absolute())
            else:
                expect_path = True
        result.append(argument)
    return result


def run_module(module, args, runtime, python=None, *, wait_on_interrupt=False):
    interpreter = Path(python).expanduser().absolute() if python else runtime_python(runtime)
    if not interpreter.is_file():
        raise FileNotFoundError(f"解释器不存在：{interpreter}；请修改 config/runtime.json")
    command = [str(interpreter), "-m", module, *_caller_path_args(module, args)]
    if wait_on_interrupt:
        # Terminal Ctrl+C reaches both processes. Let the recorder finish BLE
        # teardown and flush files instead of subprocess.call killing it.
        with subprocess.Popen(command, cwd=ROOT) as process:
            while True:
                try:
                    return process.wait()
                except KeyboardInterrupt:
                    continue
    return subprocess.call(command, cwd=ROOT)
