"""Display one MANO right-hand pose and its GaiaHand Position retargeting.

Run from the repository root; no camera or motion sequence is needed:
    python -m modules.mano.gaia_demo --mano-model-path /path/to/MANO_RIGHT.npz
"""

if __package__ in (None, ""):
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))

import argparse
from pathlib import Path
import sys
import tempfile
import time

import numpy as np

from modules.common.paths import add_dependency
add_dependency('dex')

from modules.common.paths import HAND_URDF_DIR
from modules.common.paths import OUTPUT_ROOT as WORKSPACE_OUTPUT_ROOT
RETARGET_OUTPUT_ROOT = WORKSPACE_OUTPUT_ROOT / "retargeting"
from modules.common.trajectory_io import save_trajectory


def mano_keypoints(joints, vertices=None):
    """Augment native MANO joints with mesh tips and reorder around the wrist."""
    joints = np.asarray(joints, dtype=float)
    if joints.shape == (16, 3) and vertices is not None:
        vertices = np.asarray(vertices, dtype=float)
        if vertices.shape != (778, 3) or not np.isfinite(vertices).all():
            raise ValueError("MANO vertices must have finite shape (778, 3)")
        tips = vertices[[744, 320, 443, 554, 671]]
        joints = np.concatenate([joints, tips])
    if joints.shape != (21, 3) or not np.isfinite(joints).all():
        raise ValueError("MANO joints must have finite shape (21, 3)")
    # Native MANO: wrist, index, middle, little, ring, thumb; then appended tips.
    order = [
        0, 13, 14, 15, 16, 1, 2, 3, 17, 4, 5, 6, 18,
        10, 11, 12, 19, 7, 8, 9, 20,
    ]
    return joints[order] - joints[0]


def compute_demo(model_path, pose="mean", scale=1.4):
    """Use real MANO forward kinematics and the existing Gaia Position solver."""
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError("scale must be finite and positive")
    if pose not in ("mean", "flat"):
        raise ValueError("pose must be mean or flat")
    model_path = Path(model_path).expanduser().resolve()
    if not model_path.is_file():
        raise FileNotFoundError(f"MANO model not found: {model_path}")
    if "LEFT" in model_path.stem.upper():
        raise ValueError("This demo requires a RIGHT MANO model")
    if model_path.suffix.lower() not in (".npz", ".pkl"):
        raise ValueError("MANO model must be .npz or .pkl")
    try:
        import smplx
        import torch
    except ImportError as exc:
        raise RuntimeError("MANO demo requires: python -m pip install smplx torch") from exc

    from dex_retargeting.constants import (
        HandType,
        RetargetingType,
        RobotName,
        get_default_config_path,
    )
    from dex_retargeting.retargeting_config import RetargetingConfig

    try:
        model = smplx.MANO(
            str(model_path),
            ext=model_path.suffix.lower()[1:],
            use_pca=False,
            flat_hand_mean=pose == "flat",
            is_rhand=True,
        )
    except (ImportError, AttributeError) as exc:
        raise RuntimeError(
            "Legacy MANO .pkl requires compatible chumpy. Use a cleaned "
            "MANO_RIGHT.npz; see docs/mano_gaia_workflow.md."
        ) from exc
    with torch.no_grad():
        output = model()
    joints = output.joints[0].cpu().numpy()
    raw_vertices = output.vertices[0].cpu().numpy()
    # Native MANO: fingers along -X, thumb side +Z, palm flexion -Y.
    # Gaia URDF: fingers along +Z, thumb side +Y, palm flexion +X.
    # Apply the same proper rotation to targets and the displayed human mesh.
    mano_to_gaia = np.array([[0, -1, 0], [0, 0, 1], [-1, 0, 0]])
    points = mano_keypoints(joints, raw_vertices) @ mano_to_gaia.T
    vertices = (raw_vertices - joints[0]) @ mano_to_gaia.T

    config_path = get_default_config_path(
        RobotName.gaia, RetargetingType.position, HandType.right
    )
    RetargetingConfig.set_default_urdf_dir(str(HAND_URDF_DIR))
    retargeting = RetargetingConfig.load_from_file(config_path).build()
    indices = retargeting.optimizer.target_link_human_indices
    qpos = retargeting.retarget(points[indices] * scale)
    if not np.isfinite(qpos).all():
        raise RuntimeError("Gaia retargeting returned non-finite joint angles")
    # The shared optimizer allows a 1e-3 rad boundary tolerance; export a pose
    # strictly inside the URDF limits for the static demonstration.
    limits = retargeting.optimizer.robot.joint_limits
    qpos = np.clip(qpos, limits[:, 0], limits[:, 1])
    trajectory = dict(
        human_data=points[None],
        data=qpos[None],
        meta_data=dict(
            config_path=str(config_path),
            joint_names=list(retargeting.joint_names),
            dof=len(qpos),
            fps=1.0,
            frame_indices=np.array([0]),
            source_frame_count=1,
            hand_type="right",
            retargeting_type="POSITION",
            position_scale=scale,
            coordinate_system="wrist-local, Gaia axes (-MANO_y, MANO_z, -MANO_x), meters",
            mano_model_path=str(model_path),
            mano_pose=pose,
        ),
    )
    return dict(vertices=vertices, faces=model.faces.copy()), trajectory


def show_demo(geometry, trajectory, output_image=None, no_viewer=False):
    """Show the static meshes side by side, or render one headless PNG."""
    import sapien
    from sapien.utils import Viewer

    from dex_retargeting.retargeting_config import RetargetingConfig
    from modules.visualization.robot_render import make_sapien_loadable_urdf

    sapien.render.set_viewer_shader_dir("default")
    sapien.render.set_camera_shader_dir("default")
    scene = sapien.Scene()
    scene.set_ambient_light([0.15, 0.15, 0.15])
    scene.add_directional_light([1, 1, -1], [1.5, 1.5, 1.5])
    ground_material = sapien.render.RenderMaterial()
    ground_material.base_color = [0.07, 0.09, 0.12, 1]
    ground_material.roughness = 0.9
    scene.add_ground(-0.07, render_material=ground_material)

    material = sapien.render.RenderMaterial()
    material.base_color = [0.9, 0.65, 0.5, 1]
    material.roughness = 0.8
    # The pose is static: an OBJ avoids deprecated internal-renderer APIs.
    with tempfile.TemporaryDirectory(prefix="mano-demo-") as directory:
        mesh_path = Path(directory) / "mano.obj"
        with mesh_path.open("w") as stream:
            for vertex in geometry["vertices"]:
                stream.write("v {} {} {}\n".format(*vertex))
            for face in geometry["faces"] + 1:
                stream.write("f {} {} {}\n".format(*face))
        builder = scene.create_actor_builder()
        builder.add_visual_from_file(str(mesh_path), material=material)
        human = builder.build_static(name="MANO human hand")
    human.set_pose(sapien.Pose([0, 0.16, 0]))

    RetargetingConfig.set_default_urdf_dir(str(HAND_URDF_DIR))
    config = RetargetingConfig.load_from_file(trajectory["meta_data"]["config_path"])
    robot_path = make_sapien_loadable_urdf(Path(config.urdf_path))
    try:
        loader = scene.create_urdf_loader()
        loader.fix_root_link = True
        robot = loader.load(str(robot_path))
    finally:
        # make_sapien_loadable_urdf creates a temporary standalone URDF.
        robot_path.unlink()
        robot_path.parent.rmdir()
    if robot is None:
        raise RuntimeError("SAPIEN failed to load GaiaHand")
    for link in robot.get_links():
        body = link.entity.find_component_by_type(sapien.render.RenderBodyComponent)
        if body is not None:
            for shape in body.render_shapes:
                shape.material.base_color = [0.15, 0.45, 0.7, 1]
                shape.material.metallic = 0.1
                shape.material.roughness = 0.65
    robot.set_pose(sapien.Pose([0, -0.16, 0]))
    names = trajectory["meta_data"]["joint_names"]
    mapping = [names.index(j.get_name()) for j in robot.get_active_joints()]
    robot.set_qpos(trajectory["data"][0, mapping])

    camera = scene.add_camera("MANO and GaiaHand", 1000, 650, 0.9, 0.01, 10)
    camera.set_local_pose(sapien.Pose([0.48, 0, 0.1], [0, 0, 0, -1]))
    if output_image is not None:
        import cv2

        scene.update_render()
        camera.take_picture()
        rgb = (np.clip(camera.get_picture("Color")[..., :3], 0, 1) * 255).astype(np.uint8)
        bgr = rgb[..., ::-1].copy()
        labels = [
            ("GaiaHand / Position", 110),
            ("MANO / " + trajectory["meta_data"]["mano_pose"], 620),
        ]
        for label, x in labels:
            cv2.putText(
                bgr, label, (x, 75), cv2.FONT_HERSHEY_SIMPLEX,
                0.75, (245, 245, 245), 2, cv2.LINE_AA,
            )
        output_image = Path(output_image)
        output_image.parent.mkdir(parents=True, exist_ok=True)
        if not cv2.imwrite(str(output_image), bgr):
            raise OSError(f"Could not save image: {output_image}")
        print(f"[SAVED] {output_image}")
    if not no_viewer:
        viewer = Viewer()
        try:
            viewer.set_scene(scene)
            viewer.set_camera_pose(camera.get_local_pose())
            print("[VIEW] MANO (skin) / GaiaHand (blue). Close the window or press q to exit.")
            while not viewer.closed:
                if viewer.window.key_down("q"):
                    break
                scene.update_render()
                viewer.render()
                time.sleep(1 / 60)
        finally:
            viewer.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mano-model-path", type=Path, required=True)
    parser.add_argument("--pose", choices=["mean", "flat"], default="mean")
    parser.add_argument("--scale", type=float, default=1.4)
    parser.add_argument(
        "--output-path", type=Path, default=RETARGET_OUTPUT_ROOT / "mano_demo/gaia_pose.pkl"
    )
    parser.add_argument(
        "--no-viewer", action="store_true", help="Export without opening a window."
    )
    parser.add_argument(
        "--output-image", type=Path, help="Also render a PNG; requires SAPIEN/Vulkan."
    )
    args = parser.parse_args(argv)
    try:
        paths = [args.output_path] + ([args.output_image] if args.output_image else [])
        resolved = {p.expanduser().resolve() for p in paths + [args.mano_model_path]}
        if len(resolved) != len(paths) + 1:
            raise ValueError("Model, trajectory and image paths must be different")
        geometry, trajectory = compute_demo(args.mano_model_path, args.pose, args.scale)
        args.output_path = args.output_path.expanduser()
        args.output_image = args.output_image.expanduser() if args.output_image else None
        save_trajectory(
            args.output_path, trajectory["human_data"],
            trajectory["meta_data"], trajectory["data"],
        )
        print(
            f"[OK] MANO {args.pose}: 778 vertices / 21 keypoints -> "
            f"Gaia {trajectory['data'].shape[1]} joints"
        )
        print(f"[SAVED] {args.output_path}")
        if not args.no_viewer or args.output_image:
            show_demo(geometry, trajectory, args.output_image, args.no_viewer)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f"[ERROR] {exc}\n")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
