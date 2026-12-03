# Keep direct-file execution independent of the current working directory.
if __package__ in (None, ""):
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))

from modules.common.paths import HAND_URDF_DIR, add_dependency
add_dependency('dex')

from pathlib import Path
import tempfile
from typing import Optional, List, Union, Dict
import xml.etree.ElementTree as ET

import cv2
import numpy as np
import sapien
import tqdm
import tyro
from sapien.asset import create_dome_envmap
from sapien.utils import Viewer

from dex_retargeting.retargeting_config import RetargetingConfig
from modules.common.trajectory_io import (
    load_trajectory,
    playback_indices,
    trajectory_fps,
    validate_output_path,
)

# Convert webp
# ffmpeg -i teaser.mp4 -vcodec libwebp -lossless 1 -loop 0 -preset default  -an -vsync 0 teaser.webp


def is_gaia_robot(robot_name: str) -> bool:
    return "gaiahand" in robot_name or "gaia_hand" in robot_name


def is_omnihand_robot(robot_name: str) -> bool:
    return "omnihand" in robot_name


def has_glb_urdf(robot_name: str) -> bool:
    # gaia / omnihand 没有 _glb.urdf，直接加载原始 STL urdf
    return not (is_gaia_robot(robot_name) or is_omnihand_robot(robot_name))


def make_sapien_loadable_urdf(urdf_path: Path) -> Path:
    urdf_path = urdf_path.absolute()
    tree = ET.parse(urdf_path)
    root = tree.getroot()
    package_root = urdf_path.parent
    if package_root.name == "urdf":
        package_root = package_root.parent

    for mesh in root.findall(".//mesh"):
        filename = mesh.attrib.get("filename")
        if not filename:
            continue
        if filename.startswith("package://gaiahand20_right"):
            mesh.attrib["filename"] = filename.replace(
                "package://gaiahand20_right", str(package_root), 1
            )
        elif filename.startswith("package://gaia_hand"):
            mesh.attrib["filename"] = filename.replace(
                "package://gaia_hand", str(package_root), 1
            )
        elif filename.startswith("package://omnihand_description"):
            mesh.attrib["filename"] = filename.replace(
                "package://omnihand_description", str(package_root), 1
            )

    temp_dir = Path(tempfile.mkdtemp(prefix="sapien-urdf-"))
    temp_urdf_path = temp_dir / urdf_path.name
    temp_urdf_path.write_text(ET.tostring(root, encoding="unicode"))
    return temp_urdf_path


def render_by_sapien(
    meta_data: Dict,
    data: List[Union[List[float], np.ndarray]],
    output_video_path: Optional[str] = None,
    headless: Optional[bool] = False,
):
    # Generate rendering config
    use_rt = headless
    if not use_rt:
        sapien.render.set_viewer_shader_dir("default")
        sapien.render.set_camera_shader_dir("default")
    else:
        sapien.render.set_viewer_shader_dir("rt")
        sapien.render.set_camera_shader_dir("rt")
        sapien.render.set_ray_tracing_samples_per_pixel(16)
        sapien.render.set_ray_tracing_path_depth(8)
        sapien.render.set_ray_tracing_denoiser("oidn")

    # Config is loaded only to find the urdf path and robot name
    config_path = meta_data["config_path"]
    config = RetargetingConfig.load_from_file(config_path)

    # Setup
    scene = sapien.Scene()

    # Ground
    render_mat = sapien.render.RenderMaterial()
    render_mat.base_color = [0.06, 0.08, 0.12, 1]
    render_mat.metallic = 0.0
    render_mat.roughness = 0.9
    render_mat.specular = 0.8
    scene.add_ground(-0.2, render_material=render_mat, render_half_size=[1000, 1000])

    # Lighting
    scene.add_directional_light(np.array([1, 1, -1]), np.array([3, 3, 3]))
    scene.add_point_light(np.array([2, 2, 2]), np.array([2, 2, 2]), shadow=False)
    scene.add_point_light(np.array([2, -2, 2]), np.array([2, 2, 2]), shadow=False)
    scene.set_environment_map(
        create_dome_envmap(sky_color=[0.2, 0.2, 0.2], ground_color=[0.2, 0.2, 0.2])
    )
    scene.add_area_light_for_ray_tracing(
        sapien.Pose([2, 1, 2], [0.707, 0, 0.707, 0]), np.array([1, 1, 1]), 5, 5
    )

    # Camera
    cam = scene.add_camera(
        name="Cheese!", width=600, height=600, fovy=1, near=0.1, far=10
    )
    cam.set_local_pose(sapien.Pose([0.50, 0, 0.0], [0, 0, 0, -1]))

    # Viewer
    if not headless:
        viewer = Viewer()
        viewer.set_scene(scene)
        viewer.control_window.show_origin_frame = False
        viewer.control_window.move_speed = 0.01
        viewer.control_window.toggle_camera_lines(False)
        viewer.set_camera_pose(cam.get_local_pose())
    else:
        viewer = None
    record_video = output_video_path is not None

    # Load robot and set it to a good pose to take picture
    loader = scene.create_urdf_loader()
    filepath = Path(config.urdf_path)
    robot_name = filepath.stem
    loader.load_multiple_collisions_from_file = True
    if "ability" in robot_name:
        loader.scale = 1.5
    elif "dclaw" in robot_name:
        loader.scale = 1.25
    elif "allegro" in robot_name:
        loader.scale = 1.4
    elif "shadow" in robot_name:
        loader.scale = 0.9
    elif "bhand" in robot_name:
        loader.scale = 1.5
    elif "leap" in robot_name:
        loader.scale = 1.4
    elif "svh" in robot_name:
        loader.scale = 1.5
    elif is_gaia_robot(robot_name):
        loader.scale = 1.0
    elif is_omnihand_robot(robot_name):
        loader.scale = 1.3

    if "glb" not in robot_name and has_glb_urdf(robot_name):
        filepath = str(filepath).replace(".urdf", "_glb.urdf")
    else:
        if is_gaia_robot(robot_name) or is_omnihand_robot(robot_name):
            filepath = make_sapien_loadable_urdf(filepath)
        filepath = str(filepath)
    robot = loader.load(filepath)

    if "ability" in robot_name:
        robot.set_pose(sapien.Pose([0, 0, -0.15]))
    elif "shadow" in robot_name:
        robot.set_pose(sapien.Pose([0, 0, -0.2]))
    elif "dclaw" in robot_name:
        robot.set_pose(sapien.Pose([0, 0, -0.15]))
    elif "allegro" in robot_name:
        robot.set_pose(sapien.Pose([0, 0, -0.05]))
    elif "bhand" in robot_name:
        robot.set_pose(sapien.Pose([0, 0, -0.2]))
    elif "leap" in robot_name:
        robot.set_pose(sapien.Pose([0, 0, -0.15]))
    elif "svh" in robot_name:
        robot.set_pose(sapien.Pose([0, 0, -0.13]))
    elif "inspire" in robot_name:
        robot.set_pose(sapien.Pose([0, 0, -0.15]))
    elif is_gaia_robot(robot_name):
        robot.set_pose(sapien.Pose([0, 0, -0.05]))
    elif is_omnihand_robot(robot_name):
        robot.set_pose(sapien.Pose([0, 0, -0.05]))

    # Video recorder

    # Different robot loader may have different orders for joints
    sapien_joint_names = [joint.get_name() for joint in robot.get_active_joints()]
    retargeting_joint_names = meta_data["joint_names"]
    retargeting_to_sapien = np.array(
        [retargeting_joint_names.index(name) for name in sapien_joint_names]
    ).astype(int)

    if record_video:
        Path(output_video_path).parent.mkdir(parents=True, exist_ok=True)
        writer = cv2.VideoWriter(
            output_video_path,
            cv2.VideoWriter_fourcc(*"mp4v"),
            trajectory_fps(meta_data),
            (cam.get_width(), cam.get_height()),
        )
        if not writer.isOpened():
            writer.release()
            raise OSError(f"Could not open output video: {output_video_path}")

    try:
        for index in tqdm.tqdm(playback_indices(meta_data, len(data))):
            qpos = data[index]
            robot.set_qpos(np.array(qpos)[retargeting_to_sapien])

            if not headless:
                for _ in range(2):
                    viewer.render()
            if record_video:
                scene.update_render()
                cam.take_picture()
                rgb = cam.get_picture("Color")[..., :3]
                rgb = (np.clip(rgb, 0, 1) * 255).astype(np.uint8)
                writer.write(rgb[..., ::-1])

    finally:
        if record_video:
            writer.release()

    scene = None


def main(
    pickle_path: str,
    output_video_path: Optional[str] = None,
    headless: bool = False,
):
    """
    Loads the preserved robot pose data and renders it either on screen or as an mp4 video.

    Args:
        pickle_path: Path to the .pickle file, created by `detect_from_video.py`.
        output_video_path: Path where the output video in .mp4 format would be saved.
            By default, it is set to None, implying no video will be saved.
        headless: Render without opening the viewer window.
    """
    robot_dir = HAND_URDF_DIR
    RetargetingConfig.set_default_urdf_dir(str(robot_dir))

    pickle_data = load_trajectory(pickle_path, require_robot=True)
    meta_data, data = pickle_data["meta_data"], pickle_data["data"]
    validate_output_path(pickle_path, output_video_path, meta_data)

    render_by_sapien(meta_data, data, output_video_path, headless)


if __name__ == "__main__":
    tyro.cli(main)
