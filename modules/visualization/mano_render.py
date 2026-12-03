"""SAPIEN video of changing MANO and Gaia meshes, with fixed wrists."""

from pathlib import Path
import time

import numpy as np

from modules.common.paths import HAND_URDF_DIR, add_dependency
add_dependency('dex')


def vertex_normals(vertices, faces):
    normals = np.zeros_like(vertices, dtype=np.float32)
    triangles = vertices[faces]
    face_normals = np.cross(triangles[:, 1] - triangles[:, 0],
                            triangles[:, 2] - triangles[:, 0])
    for corner in range(3):
        np.add.at(normals, faces[:, corner], face_normals)
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    return normals / np.maximum(lengths, 1e-12)


def render_motion(geometry, trajectory, output_path, show=False):
    """Write exactly one video frame for each synchronized human/robot sample."""
    import cv2
    import sapien
    from sapien.utils import Viewer

    from dex_retargeting.retargeting_config import RetargetingConfig
    from modules.common.trajectory_io import normalize_trajectory
    from modules.visualization.robot_render import make_sapien_loadable_urdf

    trajectory = normalize_trajectory(trajectory, require_robot=True, require_human=True)
    meshes = np.asarray(geometry['vertices'], dtype=np.float32)
    faces = np.asarray(geometry['faces'], dtype=np.uint32)
    if meshes.shape != (len(trajectory['data']), 778, 3) or not np.isfinite(meshes).all():
        raise ValueError('MANO meshes must have finite shape (N, 778, 3) matching robot frames')
    if faces.ndim != 2 or faces.shape[1] != 3 or not faces.size or faces.max() >= 778:
        raise ValueError('MANO triangle indices must have shape (F, 3) and be in [0, 777]')
    output_path = Path(output_path).expanduser()
    if output_path.suffix.lower() != '.mp4':
        raise ValueError('Video output must be .mp4')

    sapien.render.set_viewer_shader_dir('default')
    sapien.render.set_camera_shader_dir('default')
    scene = sapien.Scene()
    scene.set_ambient_light([0.3, 0.3, 0.3])
    scene.add_directional_light([1, 1, -1], [1.5, 1.5, 1.5])
    scene.add_directional_light([-1, -1, -1], [0.7, 0.7, 0.7], shadow=False)
    ground = sapien.render.RenderMaterial()
    ground.base_color = [0.07, 0.09, 0.12, 1]
    ground.roughness = 0.9
    scene.add_ground(-0.08, render_material=ground)
    skin = sapien.render.RenderMaterial()
    skin.base_color = [0.9, 0.65, 0.5, 1]
    skin.roughness = 0.8

    RetargetingConfig.set_default_urdf_dir(str(HAND_URDF_DIR))
    config = RetargetingConfig.load_from_file(trajectory['meta_data']['config_path'])
    urdf = make_sapien_loadable_urdf(Path(config.urdf_path))
    try:
        loader = scene.create_urdf_loader()
        loader.fix_root_link = True
        robot = loader.load(str(urdf))
    finally:
        urdf.unlink()
        urdf.parent.rmdir()
    if robot is None:
        raise RuntimeError('Could not load GaiaHand into SAPIEN')
    for link in robot.get_links():
        body = link.entity.find_component_by_type(sapien.render.RenderBodyComponent)
        if body is not None:
            for shape in body.render_shapes:
                shape.material.base_color = [0.15, 0.45, 0.7, 1]
                shape.material.metallic = 0.1
                shape.material.roughness = 0.65
    robot.set_pose(sapien.Pose([0, -0.16, 0]))
    names = trajectory['meta_data']['joint_names']
    mapping = [names.index(j.get_name()) for j in robot.get_active_joints()]
    camera = scene.add_camera('MANO to Gaia motion', 1000, 650, 0.9, 0.01, 10)
    camera.set_local_pose(sapien.Pose([0.5, 0, 0.095], [0, 0, 0, -1]))
    fps = trajectory['meta_data']['fps']
    output_path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(output_path), cv2.VideoWriter_fourcc(*'mp4v'), fps, (1000, 650))
    viewer = human = None
    try:
        if not writer.isOpened():
            raise OSError(f'Could not create MP4: {output_path}')
        if show:
            viewer = Viewer()
            viewer.set_scene(scene)
            viewer.set_camera_pose(camera.get_local_pose())
        count = len(meshes)
        for frame, (vertices, qpos) in enumerate(zip(meshes, trajectory['data'])):
            tick = time.perf_counter()
            if human is not None:
                scene.remove_entity(human)
            # CPU-fed public mesh API: no intermediate OBJ files or CUDA dependency.
            shape = sapien.render.RenderShapeTriangleMesh(
                vertices, faces, vertex_normals(vertices, faces),
                np.zeros((778, 2), dtype=np.float32), skin,
            )
            body = sapien.render.RenderBodyComponent()
            body.attach(shape)
            human = sapien.Entity()
            human.name = 'MANO motion'
            human.add_component(body)
            human.set_pose(sapien.Pose([0, 0.16, 0]))
            scene.add_entity(human)
            robot.set_qpos(qpos[mapping])
            scene.update_render()
            camera.take_picture()
            rgb = (np.clip(camera.get_picture('Color')[..., :3], 0, 1) * 255).astype(np.uint8)
            bgr = rgb[..., ::-1].copy()
            label = trajectory['meta_data'].get('retargeting_label', 'Position')
            for text, xy in [(f'GaiaHand / {label}', (65, 65)),
                             ('MANO / recorded motion', (585, 65)),
                             (f'{frame + 1}/{count}  |  {frame / fps:.2f} s', (25, 620))]:
                cv2.putText(bgr, text, xy, cv2.FONT_HERSHEY_SIMPLEX, 0.65,
                            (245, 245, 245), 2, cv2.LINE_AA)
            writer.write(bgr)
            if viewer is not None:
                if viewer.closed or viewer.window.key_down('q'):
                    viewer.close()
                    viewer = None
                else:
                    viewer.render()
                    time.sleep(max(0, 1 / fps - (time.perf_counter() - tick)))
            if (frame + 1) % 30 == 0:
                print(f'[RENDER] {frame + 1}/{count}', flush=True)
    finally:
        writer.release()
        if viewer is not None:
            viewer.close()
        if human is not None:
            scene.remove_entity(human)
    print(f'[SAVED] {output_path} ({len(meshes)} frames at {fps:g} FPS)')
