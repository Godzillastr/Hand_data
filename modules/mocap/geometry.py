"""Offline asset validation and geometry; no device or protobuf dependencies."""
import math
import numpy as np


def quaternion_matrix(values):
    """Return a rotation for SDK (qx,qy,qz,qw), or None for a zero quaternion."""
    q = np.asarray(values, dtype=float)
    if q.shape != (4,) or not np.isfinite(q).all():
        raise ValueError("四元数需要四个有限数值")
    scale = float(np.max(np.abs(q)))
    if scale == 0:
        return None
    q = q / scale
    x, y, z, w = q / np.linalg.norm(q)
    return np.array([
        [1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)],
        [2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)],
        [2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)],
    ])


def skeleton_world(skeleton, space):
    """Resolve visible joints to (world position, rotation), scoped per asset.

    Local roots are world poses. Other local poses are offsets/rotations in
    their parent's frame. Missing, cyclic or unobserved ancestors break the
    local chain. World positions do not depend on parent visibility.
    """
    if space not in ("world", "local") or not skeleton.get("is_tracked", True):
        return {}
    bones = {bone["id"]: bone for bone in skeleton["bones"]}
    resolved, visiting, failed = {}, set(), set()

    def resolve(identity):
        if identity in resolved:
            return resolved[identity]
        if identity in failed or identity in visiting or identity not in bones:
            return None
        bone = bones[identity]
        if bone["confidence"] <= 0 and not bone.get("transform_verified", False):
            failed.add(identity)
            return None
        position = np.array([bone[key] for key in ("x", "y", "z")], dtype=float)
        rotation = quaternion_matrix([bone[key] for key in ("qx", "qy", "qz", "qw")])
        if space == "world":
            resolved[identity] = (position, rotation)
            return resolved[identity]
        if rotation is None:
            failed.add(identity)
            return None
        visiting.add(identity)
        parent_id = bone["parent_id"]
        if parent_id >= 0 and parent_id != identity:
            parent = resolve(parent_id)
            if parent is None:
                visiting.remove(identity)
                failed.add(identity)
                return None
            position = parent[0] + parent[1] @ position
            rotation = parent[1] @ rotation
        visiting.remove(identity)
        resolved[identity] = (position, rotation)
        return resolved[identity]

    for identity in bones:
        resolve(identity)
    # A marker-verified descendant can establish a local transform through an
    # unobserved structural joint. That intermediate joint stays invisible.
    return {identity: pose for identity, pose in resolved.items() if bones[identity]["confidence"] > 0}


# The vendor hand manual's exact 22-node hierarchy. Some FZMotion streams
# omit ParentId entirely (proto3 then exposes zero for every joint).
_HAND_NAMES = (None, *(f"Thumb{i}" for i in range(1, 5)),
               *(f"Index{i}" for i in range(1, 5)), *(f"Middle{i}" for i in range(1, 5)),
               *(f"Ring{i}" for i in range(1, 5)), "PinkyLittle", *(f"Pinky{i}" for i in range(1, 5)))
_HAND_PARENTS = (-1, 0, 1, 2, 3, 0, 5, 6, 7, 0, 9, 10, 11, 0, 13, 14, 15, 0, 17, 18, 19, 20)
_HAND_MARKERS = ("HandM", "HandThumb", "ThumbM1", "ThumbM2", "ThumbM3",
                 "HandIndex", "IndexM1", "IndexM2", "IndexM3",
                 "HandMiddle", "MiddleM1", "MiddleM2", "MiddleM3",
                 "HandRing", "RingM1", "RingM2", "RingM3", "HandLittle",
                 "HandPinky", "PinkyM1", "PinkyM2", "PinkyM3")


def skeleton_display(skeleton, space, markers, *, verify_standard=False):
    """Adapt one documented vendor omission, without modifying recorded data.

    An exact standard hand whose parents are all zero can use the manual's
    topology. Coordinate declarations are overridden only if at least four
    current named marker correspondences, and >=75% of all correspondences,
    independently verify a candidate. Tolerance is 1% of median bone offset
    length, so it does not assume a measurement unit. Unobserved bones are
    never made visible unless their position has a confirming current marker.
    ``verify_standard`` also enables this evidence check when the vendor
    already supplied the exact documented parent hierarchy.
    """
    bones = skeleton.get("bones", ())
    by_id = {bone["id"]: bone for bone in bones}
    standard = (skeleton.get("type") == 1 and len(bones) == 22 and set(by_id) == set(range(22))
                and by_id[0]["name"] in ("LeftHand", "RightHand")
                and all(by_id[i]["name"] == _HAND_NAMES[i] for i in range(1, 22))
                and (all(bone["parent_id"] == 0 for bone in bones)
                     or (verify_standard and all(by_id[i]["parent_id"] == _HAND_PARENTS[i]
                                                 for i in range(1, 22)))))
    if not standard:
        return skeleton, space, []
    adapted = dict(skeleton, bones=[dict(bone, parent_id=_HAND_PARENTS[bone["id"]]) for bone in bones])
    warnings = (["灵巧手父级未提供：采用说明书的22关节层级"]
                if all(bone["parent_id"] == 0 for bone in bones) else [])
    # Resolve hypothetical geometry without confidence gating only for the
    # marker comparison. Confidence is still enforced on the final display.
    candidate = dict(adapted, bones=[dict(bone, confidence=1.) for bone in adapted["bones"]])
    local = skeleton_world(candidate, "local")
    world = skeleton_world(candidate, "world")
    named = {}
    for marker in markers:
        name = marker.get("name", "")
        named.setdefault(name, []).append(marker)
    pairs = {}
    for identity, suffix in enumerate(_HAND_MARKERS):
        matches = named.get(skeleton["name"] + suffix, [])
        if len(matches) == 1:
            pairs[identity] = np.array([matches[0][key] for key in ("x", "y", "z")])
    lengths = [float(np.linalg.norm([bone[key] for key in ("x", "y", "z")]))
               for bone in bones if bone["id"] != 0]
    lengths = [length for length in lengths if length > 0]
    tolerance = max(float(np.median(lengths)) * 0.01, 1e-9) if lengths else 1e-9

    def fits(poses):
        errors = [float(np.linalg.norm(poses[i][0] - point)) if i in poses else math.inf
                  for i, point in pairs.items() if i != 0]
        return (len(errors) >= 4 and np.median(errors) <= tolerance
                and sum(error <= tolerance for error in errors) >= max(4, math.ceil(len(errors) * 0.75)))

    local_fits, world_fits = fits(local), fits(world)
    verified = None
    if local_fits and not world_fits:
        verified = "local"
    elif world_fits and not local_fits:
        verified = "world"
    if verified:
        if space != verified:
            warnings.append(f"灵巧手坐标经散点验证为 {verified}（原设置 {space}）")
        space = verified
        poses = local if space == "local" else world
        verified_ids = set()
        for bone in adapted["bones"]:
            identity = bone["id"]
            if (identity in pairs and identity in poses
                    and np.linalg.norm(poses[identity][0] - pairs[identity]) <= tolerance):
                verified_ids.add(identity)
                if bone["confidence"] <= 0:
                    bone["confidence"] = 1.
                    bone["marker_verified"] = True
        if space == "local":
            adapted_bones = {bone["id"]: bone for bone in adapted["bones"]}
            for identity in verified_ids:
                parent = adapted_bones[identity]["parent_id"]
                while parent >= 0:
                    if adapted_bones[parent]["confidence"] <= 0:
                        adapted_bones[parent]["transform_verified"] = True
                    parent = adapted_bones[parent]["parent_id"]
    return adapted, space, warnings


def _number(value):
    if isinstance(value, bool):
        raise ValueError("资产数值不能为布尔值")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("资产包含非有限数值")
    return value


def _identity(value):
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("资产/关节 ID 必须是整数")
    return value


def _items(data, key):
    value = data.get(key, [])
    if not isinstance(value, list):
        raise ValueError(f"{key} 必须是列表")
    if any(not isinstance(item, dict) for item in value):
        raise ValueError(f"{key} 的元素必须是对象")
    return value


def _pose(value):
    result = dict(value, id=_identity(value["id"]), name=str(value.get("name", "")))
    for key in ("x", "y", "z", "qx", "qy", "qz", "qw"):
        result[key] = _number(value[key])
    return result


def validate_assets(data):
    """Validate new JSONL fields while accepting marker-only legacy records."""
    rigid_bodies = []
    ids = set()
    for value in _items(data, "rigid_bodies"):
        body = _pose(value)
        if body["id"] in ids or not isinstance(body.get("is_tracked"), bool):
            raise ValueError("重复的刚体 ID 或无效跟踪状态")
        ids.add(body["id"])
        rigid_bodies.append(body)
    groups = []
    for key in ("custom_skeletons", "skeletons"):
        skeletons, asset_ids = [], set()
        for value in _items(data, key):
            identity = _identity(value["id"])
            if identity in asset_ids:
                raise ValueError("同一资产类别内存在重复的骨架 ID")
            asset_ids.add(identity)
            if key == "custom_skeletons":
                _identity(value["type"])
            elif not isinstance(value.get("is_tracked"), bool):
                raise ValueError("骨架跟踪状态必须是布尔值")
            bones, bone_ids = [], set()
            for item in _items(value, "bones"):
                bone = _pose(item)
                if bone["id"] in bone_ids:
                    raise ValueError("同一骨架内存在重复的关节 ID")
                bone_ids.add(bone["id"])
                bone["parent_id"] = _identity(item["parent_id"])
                for field in ("confidence", "angle_x", "angle_y", "angle_z"):
                    bone[field] = _number(item[field])
                bones.append(bone)
            skeletons.append(dict(value, id=identity, name=str(value.get("name", "")), bones=bones))
        groups.append(tuple(skeletons))
    return tuple(rigid_bodies), *groups


def recording_limits(frames, space, include_markers=True):
    """Include actual visible asset geometry even when independent markers are absent."""
    points = []
    for frame in frames:
        if include_markers:
            points.extend([m[key] for key in ("x", "y", "z")] for m in frame.markers)
        points.extend([b[key] for key in ("x", "y", "z")]
                      for b in frame.rigid_bodies if b["is_tracked"])
        for skeleton in (*frame.custom_skeletons, *frame.skeletons):
            adapted, actual_space, _ = skeleton_display(skeleton, space, frame.markers)
            points.extend(pose[0] for pose in skeleton_world(adapted, actual_space).values())
    low, high = ((np.min(points, axis=0), np.max(points, axis=0)) if points else
                 (np.full(3, -1.), np.full(3, 1.)))
    center = (low + high) / 2
    half = max(float((high - low).max()) * 0.6, 1.)
    return center - half, center + half
