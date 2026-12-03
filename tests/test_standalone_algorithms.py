"""Canonical algorithms remain importable without the removed example package."""
import ast
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_business_modules_do_not_import_example():
    paths = list((ROOT / 'modules/mano').glob('*.py')) + list((ROOT / 'modules/retargeting').glob('*.py'))
    paths += [ROOT / 'modules/visualization/mano_render.py', ROOT / 'modules/visualization/robot_render.py', ROOT / 'modules/common/single_hand_detector.py']
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text())):
            names = [node.module or ''] if isinstance(node, ast.ImportFrom) else [a.name for a in node.names] if isinstance(node, ast.Import) else []
            assert not any(name == 'example' or name.startswith('example.') for name in names), path


def test_canonical_algorithms_without_legacy_namespace():
    code = '''
import sys
import importlib.abc
class BlockLegacy(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'example' or fullname.startswith('example.'):
            raise ImportError('legacy namespace unavailable')
sys.meta_path.insert(0, BlockLegacy())
from modules.mano.motion import validate_motion
from modules.retargeting.position import retarget_motion
from modules.retargeting.video_pipeline import process_video
from modules.retargeting.mimic_backend import METHODS
from modules.visualization.mano_render import vertex_normals
from modules.visualization.robot_render import make_sapien_loadable_urdf
'''
    result = subprocess.run([sys.executable, '-c', code], cwd='/tmp', env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_default_arguments_use_migrated_resources(monkeypatch):
    import argparse
    from modules.common.paths import MANO_MODEL_PATH, MANO_SAMPLE_PATH
    from modules.retargeting import retarget_mano_sequence, compare_mimic_gaia
    assert MANO_MODEL_PATH.is_file()
    assert MANO_SAMPLE_PATH.is_file()
    class Parsed(Exception):
        pass
    def capture(parser, *args, **kwargs):
        defaults = {action.dest: action.default for action in parser._actions}
        assert defaults['input_path'] == MANO_SAMPLE_PATH
        assert defaults['mano_model_path'] == MANO_MODEL_PATH
        raise Parsed
    monkeypatch.setattr(argparse.ArgumentParser, 'parse_args', capture)
    import pytest
    for module in (retarget_mano_sequence, compare_mimic_gaia):
        with pytest.raises(Parsed):
            module.main([])
