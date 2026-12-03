from modules.common.paths import ROOT, DEX_SOURCE_ROOT
from pathlib import Path


SCRIPT_PATH = (
    ROOT / "modules/visualization/robot_render.py"
)


def test_render_robot_hand_supports_gaia_without_glb_rewrite():
    source = SCRIPT_PATH.read_text()
    assert '"gaiahand" in robot_name' in source
    assert "has_glb_urdf" in source
    assert "make_sapien_loadable_urdf" in source
    assert "package://gaiahand20_right" in source
    assert 'if "glb" not in robot_name and has_glb_urdf(robot_name):' in source
    assert "gaiahand20_right_glb.urdf" not in source
