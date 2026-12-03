"""Draw recorded rigid poses and skeletons on an existing 3D axis."""
import colorsys
import numpy as np

from modules.mocap.geometry import quaternion_matrix, skeleton_world, skeleton_display


def draw_assets(axes, frame, space, axis_length):
    artists, warnings = [], []
    for body in frame.rigid_bodies:
        if not body["is_tracked"]:
            continue
        position = np.array([body[key] for key in ("x", "y", "z")])
        artists.append(axes.scatter(*position, s=35, marker="s", color="#515d72"))
        artists.append(axes.text(*position, body["name"] or f"Rigid {body['id']}", fontsize=8))
        rotation = quaternion_matrix([body[key] for key in ("qx", "qy", "qz", "qw")])
        if rotation is None:
            warnings.append("刚体四元数为零：仅显示位置")
            continue
        for column, color in zip(rotation.T, ("#db4545", "#28934b", "#336ddd")):
            end = position + column * axis_length
            artists.extend(axes.plot(*np.array([position, end]).T, color=color, linewidth=2))

    skeletons = (*frame.custom_skeletons, *frame.skeletons)
    if skeletons and space not in ("world", "local"):
        warnings.append("骨架坐标模式未知：用 --skeleton-space world/local 指定")
    for index, skeleton in enumerate(skeletons):
        skeleton, actual_space, notices = skeleton_display(skeleton, space, frame.markers)
        warnings.extend(notices)
        world = skeleton_world(skeleton, actual_space)
        if not world:
            continue
        color = colorsys.hsv_to_rgb((index * 0.38 + 0.53) % 1, 0.8, 0.75)
        points = np.array([pose[0] for pose in world.values()])
        artists.append(axes.scatter(*points.T, color=color, s=18, depthshade=False))
        for bone in skeleton["bones"]:
            identity, parent = bone["id"], bone["parent_id"]
            if identity in world and parent in world and parent != identity:
                line = np.array([world[parent][0], world[identity][0]])
                artists.extend(axes.plot(*line.T, color=color, linewidth=2.2))
        # First visible joint anchors the asset label; joint IDs are scoped to
        # each skeleton so a left and right hand can both have IDs 0..21.
        label = skeleton["name"] or f"Skeleton {skeleton['id']}"
        artists.append(axes.text(*points[0], label, fontsize=8, color=color))
    return artists, list(dict.fromkeys(warnings))
