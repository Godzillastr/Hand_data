"""Same-recording seven-method comparison with real solver subprocesses."""
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / 'tests/hdx/fixtures/fzmotion_right_hand.json'
METHODS = ('joint_angle', 'position', 'vector', 'keyvector', 'dexpilot', 'hybrid', 'ako')


def session_fixture(path):
    fixture = json.loads(FIXTURE.read_text())
    missing = dict(fixture['data'], custom_skeletons=[])
    path.mkdir()
    (path / 'metadata.json').write_text(json.dumps({'coordinate_unit': 'mm'}))
    with (path / 'mocap_raw.jsonl').open('w') as stream:
        for i, data in enumerate([fixture['data'], fixture['motion_data'], missing, fixture['data']]):
            stream.write(json.dumps({'received_monotonic_ns': 7000000000 + i * 50000000,
                                     'data': dict(data, frame_number=300 + i)}) + '\n')
    return path


def test_requires_seven_unique_supported_methods():
    from modules.retargeting.fzmotion_comparison import validate_methods
    assert validate_methods(METHODS) == list(METHODS)
    for methods in (METHODS[:6], (*METHODS[:6], 'hybrid'), (*METHODS[:6], 'geort')):
        with pytest.raises(ValueError):
            validate_methods(methods)


def test_preparation_preserves_timestamps_invalid_observations_and_tip_geometry(tmp_path):
    pytest.importorskip('mujoco')
    from modules.retargeting.fzmotion_comparison import prepare_comparison
    from modules.retargeting.fzmotion_hand import load_hand_session, sha256
    import mujoco
    source = session_fixture(tmp_path / 'session')
    recording = load_hand_session(source)
    digest = sha256(recording['source'])
    output = tmp_path / 'comparison'
    manifest = prepare_comparison(recording, output, METHODS)
    data = np.load(output / 'input.npz', allow_pickle=False)
    np.testing.assert_allclose(data['times'], [0., .05, .10, .15])
    np.testing.assert_array_equal(data['frame_numbers'], [300, 301, 302, 303])
    np.testing.assert_array_equal(data['observation_valid'], [True, True, False, True])
    assert np.isnan(data['targets'][2]).all()
    np.testing.assert_allclose(data['targets'][data['observation_valid'], 0], 0, atol=1e-9)
    assert manifest['scale'] > 0
    assert manifest['methods'] == list(METHODS)
    assert sha256(recording['source']) == digest
    model = mujoco.MjModel.from_xml_path(str(output / 'model/right_hand.xml'))
    native = mujoco.MjData(model)
    mujoco.mj_forward(model, native)
    # The derived URDF's fixed virtual tips must have the exact stored local
    # offsets, rather than the distal joint origins used by legacy configs.
    import xml.etree.ElementTree as ET
    urdf = ET.parse(output / 'model/gaia_comparison.urdf').getroot()
    for finger in ('thumb', 'index', 'middle', 'ring', 'little'):
        joint = urdf.find(f"joint[@name='right_{finger}_comparison_tip_joint']")
        assert joint is not None
        offset = np.fromstring(joint.find('origin').get('xyz'), sep=' ')
        np.testing.assert_allclose(offset, model.site(f'right_{finger}_tip').pos, atol=1e-12)
    with pytest.raises(ValueError):
        prepare_comparison(recording, source / 'results', METHODS)
    with pytest.raises(ValueError):
        prepare_comparison(recording, output, METHODS)


def test_workflow_help_outside_project():
    result = subprocess.run([sys.executable, str(ROOT / 'workflow/retargeting/fzmotion_gaia_compare.py'), '--help'],
                            cwd='/tmp', text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert '--methods' in result.stdout and '--session' in result.stdout


@pytest.fixture(scope='module')
def real_comparison(tmp_path_factory):
    pytest.importorskip('mujoco')
    from modules.retargeting.fzmotion_comparison import prepare_comparison, solve_comparison
    from modules.retargeting.fzmotion_hand import load_hand_session
    root = tmp_path_factory.mktemp('seven-methods')
    output = root / 'comparison'
    recording = load_hand_session(session_fixture(root / 'session'))
    prepare_comparison(recording, output, METHODS)
    solve_comparison(output)
    return output


def test_real_seven_methods_share_timing_bounds_couplings_and_invalid_rows(real_comparison):
    output = real_comparison
    manifest = json.loads((output / 'manifest.json').read_text())
    common = np.load(output / 'input.npz', allow_pickle=False)
    limits = np.array(manifest['joint_limits_rad'])
    names = manifest['joint_names']
    for method in METHODS:
        data = np.load(output / method / 'trajectory.npz', allow_pickle=False)
        np.testing.assert_array_equal(data['times'], common['times'])
        assert data['angles'].shape == (4, 20)
        assert data['valid'][0] and data['valid'][1], method
        assert not data['valid'][2], method
        assert np.isnan(data['angles'][2]).all()
        q = data['angles'][data['valid']]
        assert np.all(q >= limits[:, 0] - 1e-7) and np.all(q <= limits[:, 1] + 1e-7)
        for finger in ('index', 'middle', 'ring', 'little'):
            np.testing.assert_allclose(q[:, names.index(f'right_{finger}_joint_3')],
                                       q[:, names.index(f'right_{finger}_joint_4')], atol=1e-7)
        assert np.isfinite(data['tip_error_m'][data['valid']]).all()
    assert (output / 'summary.csv').is_file()
    summary = json.loads((output / 'summary.json').read_text())
    assert [row['method'] for row in summary] == list(METHODS)
    for row in summary:
        assert row['common_valid_frames'] == 3
        assert row['common_mean_tip_error_mm'] == pytest.approx(row['mean_tip_error_mm'])
        assert row['common_mean_direction_error_deg'] == pytest.approx(row['mean_direction_error_deg'])


def test_eight_panel_figure_preserves_order_shared_frame_and_invalid_status(real_comparison):
    from modules.visualization.fzmotion_comparison import show_comparison
    preview = real_comparison / 'comparison.png'
    viewer = show_comparison(real_comparison, preview=preview)
    assert viewer.axes.shape == (2, 4)
    assert viewer.method_names == list(METHODS)
    assert preview.stat().st_size > 40000
    viewer.seek(.10)
    assert viewer.index == 2
    assert all('INVALID' in text.get_text() for text in viewer.method_status)
