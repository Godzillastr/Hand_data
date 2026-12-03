"""The reorganized workspace must not need any removed project directory."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_new_resource_roots_and_default_models_exist():
    from modules.common.paths import SDK_ROOT, HAND_URDF_DIR, MANO_MODEL_PATH, MANO_SAMPLE_PATH, COMBINED_DATA_ROOT
    assert (SDK_ROOT / 'fzmotion/LusterFrameStruct.desc').is_file()
    assert (HAND_URDF_DIR / 'gaia_hand/gaiahand20_right.urdf').is_file()
    assert MANO_MODEL_PATH.is_file()
    assert MANO_SAMPLE_PATH.is_file()
    assert any(COMBINED_DATA_ROOT.glob('*/glove_raw.jsonl'))


def test_configured_local_environments_start_without_old_import_paths():
    from modules.common.paths import runtime_python
    for name, packages in [('capture', 'bleak,numpy,matplotlib'), ('mimic', 'mujoco,numpy')]:
        result = subprocess.run([str(runtime_python(name)), '-c',
            'import ' + packages + '; import sys; print(sys.prefix)'],
            cwd='/tmp', capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert str(runtime_python(name).parent.parent.resolve()) in result.stdout


def test_default_protocol_is_loaded_without_legacy_sdk_package():
    from modules.mocap.fzmotion import decode_frame
    frame = decode_frame(bytes.fromhex('082a10e807'))
    assert frame['frame_number'] == 42


def test_historical_input_paths_resolve_to_migrated_data():
    from modules.common.paths import resolve_resource_path, MANO_SAMPLE_PATH
    assert resolve_resource_path(ROOT / 'dex-retargeting/output/mano_demo/interhand_sample.npz') == MANO_SAMPLE_PATH


def test_historical_trajectory_config_resolves_without_editing_recording():
    from modules.common.trajectory_io import load_trajectory
    recording = ROOT / 'output/archive/dex/mano_demo/gaia_motion.pkl'
    before = recording.read_bytes()
    result = load_trajectory(recording, require_robot=True)
    config = Path(result['meta_data']['config_path'])
    assert config.is_file(), config
    assert str(ROOT / 'third_party') in str(config)
    assert recording.read_bytes() == before


def test_saved_absolute_paths_survive_workspace_rename(tmp_path, monkeypatch):
    from modules.common import paths
    new_root = tmp_path / 'Hand_Motion'
    model = new_root / 'resources/robots/hand.urdf'
    model.parent.mkdir(parents=True)
    model.write_text('<robot name="test"/>')
    monkeypatch.setattr(paths, 'ROOT', new_root)
    old_path = tmp_path / 'Hand/resources/robots/hand.urdf'
    assert paths.resolve_resource_path(old_path) == model
    unrelated = tmp_path / 'Hand_Other/resources/robots/hand.urdf'
    assert paths.resolve_resource_path(unrelated) == unrelated


def test_saved_absolute_paths_survive_nested_hand_data_layout(tmp_path, monkeypatch):
    from modules.common import paths
    workspace = tmp_path / 'Hand_Motion'
    project = workspace / 'Hand_data'
    resource = project / 'resources/robots/hand.urdf'
    resource.parent.mkdir(parents=True)
    resource.write_text('<robot name="test"/>')
    monkeypatch.setattr(paths, 'ROOT', project)
    for old_root in (tmp_path / 'Hand', workspace):
        assert paths.resolve_resource_path(old_root / 'resources/robots/hand.urdf') == resource
    sibling = workspace / 'hand_embodiment/not-present.json'
    assert paths.resolve_resource_path(sibling) == sibling
    unrelated = tmp_path / 'Hand_Other/resources/robots/hand.urdf'
    assert paths.resolve_resource_path(unrelated) == unrelated
