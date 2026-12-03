"""Convert the supplied Motar asset layout to an offline JSONL replay session.

This is a sample-validated binary reader, not a general vendor specification.
Uninterpreted configuration/rigid fields are retained; unsupported sections fail
closed. No device, BLE or vendor runtime is imported.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path
import struct

import numpy as np

from modules.mocap.fmdata import FORMAT_VERSION, SOFTWARE_VERSION, FormatError, Reader, split_blocks
from modules.mocap.geometry import quaternion_matrix, skeleton_display, skeleton_world, validate_assets


POSE_KEYS = ("x", "y", "z", "qx", "qy", "qz", "qw")
BONE_KEYS = (*POSE_KEYS, "confidence", "angle_x", "angle_y", "angle_z")


@dataclass
class AssetRecording:
    metadata: dict
    frames: list
    report: dict


def _finite(values):
    if not all(math.isfinite(v) for v in values):
        raise FormatError("资产字段包含非有限数值")
    return values


def _count(reader, minimum=4):
    count, = reader.unpack("<I")
    if count > (len(reader.data) - reader.pos) // minimum:
        raise FormatError(f"偏移 {reader.pos - 4} 的元素数量越界：{count}")
    return count


def _end(reader):
    if reader.pos != len(reader.data):
        raise FormatError(f"数据块有 {len(reader.data) - reader.pos} 个未识别字节")


def _add_unique(items, identity, item):
    if identity in items:
        raise FormatError(f"重复的资产/关节/标记点 ID：{identity}")
    items[identity] = item


def _templates(reader, hand=False):
    result = {}
    for _ in range(_count(reader, 18)):
        identity, = reader.unpack("<I")
        name = reader.string()
        if not hand:
            alias = reader.string()
        point = _finite(reader.unpack("<3f"))
        if hand:
            flags, = reader.unpack("<I")
            alias = reader.string()
        item = dict(id=identity, name=name, alias=alias, **dict(zip("xyz", point)))
        if hand:
            item["source_flags"] = flags
        _add_unique(result, identity, item)
    return result


def _rigid_config(payload):
    reader, result = Reader(payload), {}
    for _ in range(_count(reader, 100)):
        identity, group = reader.unpack("<II")
        name = reader.string()
        # Reserved/style/reference-pose fields, retained without assigning units.
        start = reader.pos
        reader.skip(79)
        opaque = payload[start:reader.pos].hex()
        markers = _templates(reader)
        start = reader.pos
        reader.skip(12)
        _add_unique(result, identity, dict(id=identity, name=name, source_group=group,
                    source_config_hex=opaque, source_settings_hex=payload[start:reader.pos].hex(),
                    markers=markers))
    _end(reader)
    return result


def _hand_config(payload):
    reader, result = Reader(payload), {}
    for _ in range(_count(reader, 16)):
        identity, kind = reader.unpack("<II")
        name, bones = reader.string(), {}
        for _ in range(_count(reader, 50)):
            bone_name = reader.string()
            bone_id, parent = reader.unpack("<Ii")
            pose = _finite(reader.unpack("<7f"))
            groups = []
            for group in range(2):
                groups.append([reader.unpack("<I")[0] for _ in range(_count(reader))])
            color, flags = reader.unpack("<II")
            _add_unique(bones, bone_id, dict(id=bone_id, name=bone_name, parent_id=parent,
                         reference_pose=dict(zip(POSE_KEYS, pose)), source_marker_groups=groups,
                         source_color=color, source_flags=flags))
        for bone in bones.values():
            seen, current = set(), bone["id"]
            while current >= 0:
                if current in seen or current not in bones:
                    raise FormatError("骨架父节点缺失或形成循环")
                seen.add(current)
                current = bones[current]["parent_id"]
        settings = reader.unpack("<8B")
        markers = _templates(reader, hand=True)
        _add_unique(result, identity, dict(id=identity, type=kind, name=name, bones=bones,
                                         source_settings=settings, markers=markers))
    _end(reader)
    return result


def _observations(reader, camera_names):
    result = []
    for _ in range(_count(reader, 5)):
        name, index = reader.string(), reader.unpack("<I")[0]
        if name not in camera_names or any(o["camera"] == name for o in result):
            raise FormatError("标记点引用未知或重复的相机")
        if index >= camera_names[name]:
            raise FormatError("标记点的相机二维观测索引越界")
        result.append(dict(camera=name, index=index))
    return result


def _asset_markers(reader, templates, camera_names):
    result, seen = [], set()
    for _ in range(_count(reader, 24)):
        identity, x, y, z, auxiliary = reader.unpack("<I4f")
        _finite((x, y, z, auxiliary))
        if identity not in templates or identity in seen:
            raise FormatError("资产标记点 ID 未定义或重复")
        seen.add(identity)
        result.append(dict(id=identity, name=templates[identity]["name"], x=x, y=y, z=z,
                           source_auxiliary=auxiliary,
                           camera_observations=_observations(reader, camera_names)))
    return result


def _frame(payload, expected, camera_count, rigids, hands):
    reader = Reader(payload)
    identity, = reader.unpack("<I")
    if identity != expected:
        raise FormatError(f"帧序号错误：预期 {expected}，实际 {identity}")
    reader.skip(8)
    stamp, = reader.unpack("<Q")
    reader.skip(26)
    markers, seen, observations = [], set(), []
    for _ in range(_count(reader, 32)):
        mid, x, y, z, flags = reader.unpack("<IfffI")
        name = reader.string()
        auxiliary, = reader.unpack("<f")
        _finite((x, y, z, auxiliary))
        if mid in seen:
            raise FormatError("重复的独立标记点 ID")
        seen.add(mid)
        # Camera names are checked after the per-frame 2D camera table is read.
        obs = []
        for _ in range(_count(reader, 5)):
            obs.append(dict(camera=reader.string(), index=reader.unpack("<I")[0]))
        observations.append(obs)
        markers.append(dict(id=mid, name=name, x=x, y=y, z=z, source_flags=flags,
                            source_auxiliary=auxiliary, camera_observations=obs))
    count = _count(reader)
    if count != camera_count:
        raise FormatError("逐帧相机数量与配置不一致")
    camera_names = {}
    for _ in range(count):
        name = reader.string()
        if name in camera_names:
            raise FormatError("重复的逐帧相机名称")
        points = _count(reader, 16)
        camera_names[name] = points
        reader.skip(points * 16)
    for obs in observations:
        names = [o["camera"] for o in obs]
        if len(set(names)) != len(names) or not set(names) <= camera_names.keys():
            raise FormatError("独立标记点引用未知或重复的相机")
        if any(o["index"] >= camera_names[o["camera"]] for o in obs):
            raise FormatError("独立标记点的相机二维观测索引越界")
    bodies, body_ids = [], set()
    for _ in range(_count(reader, 140)):
        mid, *values = reader.unpack("<I4B32f")
        flags, floats = values[:4], _finite(values[4:])
        if mid not in rigids or mid in body_ids or any(v not in (0, 1) for v in flags):
            raise FormatError("不支持的刚体 ID/状态字段")
        body_ids.add(mid)
        bodies.append(dict(id=mid, name=rigids[mid]["name"], is_tracked=bool(flags[0]),
                           **dict(zip(POSE_KEYS, floats[1:8])), source_flags=flags,
                           source_float_fields=floats,
                           observed_markers=_asset_markers(reader, rigids[mid]["markers"], camera_names)))
    # Ordinary skeletons occupy their own section; this recording has none.
    if reader.unpack("<I")[0] != 0:
        raise FormatError("尚未支持此 fmdata 的普通骨架字段")
    skeletons, skeleton_ids = [], set()
    for _ in range(_count(reader, 12)):
        mid, kind = reader.unpack("<II")
        if mid not in hands or mid in skeleton_ids or hands[mid]["type"] != kind:
            raise FormatError("自定义骨架 ID/类型与配置不一致")
        skeleton_ids.add(mid)
        config, bones, bone_ids = hands[mid], [], set()
        for _ in range(_count(reader, 48)):
            bone_id, *values = reader.unpack("<I11f")
            _finite(values)
            if bone_id not in config["bones"] or bone_id in bone_ids:
                raise FormatError("未定义或重复的关节 ID")
            bone_ids.add(bone_id)
            b = config["bones"][bone_id]
            bones.append(dict(id=bone_id, name=b["name"], parent_id=b["parent_id"],
                              **dict(zip(BONE_KEYS, values))))
        if bone_ids != set(config["bones"]):
            raise FormatError("逐帧关节列表与配置不一致")
        skeletons.append(dict(id=mid, type=kind, name=config["name"], bones=bones,
                             observed_markers=_asset_markers(reader, config["markers"], camera_names)))
    # Eleven empty trailing sections in the supplied layout. Nonempty sections
    # need their own parser; never silently discard them as padding.
    if reader.data[reader.pos:] != bytes(44):
        raise FormatError("尚未支持此帧的尾部资产布局（预期 11 个空字段）")
    merged = list(markers)
    for asset in (*bodies, *skeletons):
        for marker in asset["observed_markers"]:
            if marker["id"] in seen:
                raise FormatError("不同资产之间出现重复的标记点 ID")
            seen.add(marker["id"])
            merged.append(marker)
    result = dict(frame_number=identity, source_timestamp=stamp,
                  source_timestamp_unit="us", independent_markers=markers, markers=merged,
                  rigid_bodies=bodies, rigid_body_count=len(bodies), custom_skeletons=skeletons,
                  skeletons=[], marker_sets=0, marker_set_data=[])
    validate_assets(result)
    return result


def read_fmdata(path):
    path = Path(path).expanduser().resolve()
    raw = path.read_bytes()
    blocks = split_blocks(raw)

    def block(index):
        offset, size = blocks[index]
        return raw[offset + 4:offset + 4 + size]

    if len(blocks) < 15:
        raise FormatError("不是已验证的 Motar 刚体/自定义骨架布局")
    header = Reader(block(0))
    metadata = {key: header.string() for key in ("format_version", "software", "recording_name",
                "recorded_local_time", "coordinate_space", "unit")}
    if (metadata["format_version"], metadata["software"]) != (FORMAT_VERSION, SOFTWARE_VERSION):
        raise FormatError("尚未支持此 fmdata 版本")
    header.skip(9)
    count, fps = header.unpack("<II")
    if not 0 < fps <= 10000 or count != len(blocks) - 14:
        raise FormatError("文件头帧数/帧率与数据块不一致")
    camera_count, = struct.unpack_from("<I", block(1))
    if not 0 < camera_count < 10000:
        raise FormatError("相机数量无效")
    for index in (2, 4, 9, 10, 11, 12):
        if block(index) != bytes(4):
            raise FormatError(f"尚未支持配置块 {index} 的资产类型")
    frames = blocks[13:-1]
    footer = block(-1)
    if len(footer) != count * 8 + 4 or struct.unpack_from("<I", footer, len(footer)-4)[0] != count:
        raise FormatError("帧索引表长度或帧数错误")
    offsets = struct.unpack_from("<" + "Q" * count, footer)
    if list(offsets) != [o for o, _ in frames]:
        raise FormatError("帧索引偏移错误")
    rigids, hands = _rigid_config(block(3)), _hand_config(block(5))
    decoded, previous = [], None
    for index, (offset, size) in enumerate(frames, 1):
        try:
            frame = _frame(raw[offset+4:offset+4+size], index, camera_count, rigids, hands)
            stamp = frame["source_timestamp"]
            if previous is not None and stamp <= previous:
                raise FormatError("源时间戳没有严格递增")
            previous = stamp
            decoded.append(frame)
        except (FormatError, ValueError, struct.error) as exc:
            raise FormatError(f"文件帧 {index}、偏移 {offset}：{exc}") from exc
    spaces, hand_errors, rigid_errors = Counter(), [], []
    derived = Counter()
    for frame in decoded:
        for hand in frame["custom_skeletons"]:
            original = {b["id"]: b["confidence"] for b in hand["bones"]}
            adapted, space, warnings = skeleton_display(hand, "unknown", frame["markers"], verify_standard=True)
            if space not in ("local", "world"):
                raise FormatError(f"帧 {frame['frame_number']} 的骨架坐标无法通过标记点验证")
            spaces[space] += 1
            for bone in adapted["bones"]:
                if bone["confidence"] != original[bone["id"]]:
                    bone["source_confidence"] = original[bone["id"]]
                    derived["marker_verified_joints"] += 1
                if bone.get("transform_verified"):
                    derived["verified_structural_transforms"] += 1
            # Only include actual marker-linked joints. PinkyLittle is a
            # structural pivot, not the similarly named HandLittle marker.
            poses = skeleton_world(adapted, space)
            for bone in adapted["bones"]:
                refs = hands[hand["id"]]["bones"][bone["id"]]["source_marker_groups"][1]
                if bone["id"] not in poses or len(refs) != 1:
                    continue
                point = next((m for m in hand["observed_markers"] if m["id"] == refs[0]), None)
                if point:
                    hand_errors.append(float(np.linalg.norm(poses[bone["id"]][0] - [point[k] for k in "xyz"])))
            hand.update(adapted)
        for body in frame["rigid_bodies"]:
            rotation = quaternion_matrix([body[k] for k in POSE_KEYS[3:]])
            if rotation is None:
                raise FormatError("刚体四元数无效")
            for marker in body["observed_markers"]:
                reference = rigids[body["id"]]["markers"][marker["id"]]
                predicted = np.array([body[k] for k in "xyz"]) + rotation @ [reference[k] for k in "xyz"]
                rigid_errors.append(float(np.linalg.norm(predicted - [marker[k] for k in "xyz"])))
    if len(spaces) > 1:
        raise FormatError("会话内存在混合的骨架坐标模式")
    metadata.update(source_file=str(path), source_sha256=hashlib.sha256(raw).hexdigest(),
                    frame_count=count, frame_rate_hz=fps, camera_count=camera_count,
                    skeleton_space=next(iter(spaces), "unknown"),
                    coordinate_unit=metadata["unit"], up_axis="unknown", mode="fmdata_conversion",
                    time_basis="offline elapsed source microseconds mapped to received_monotonic_ns; not a live receive clock",
                    source_timestamp_unit="us", conversion_ok=True,
                    reader_scope="sample-validated Motar rigid/custom-hand layout; not a vendor format specification",
                    configuration_blocks_hex=[block(i).hex() for i in range(13)],
                    source_config=dict(rigid_bodies=rigids, custom_skeletons=hands))
    report = dict(frame_count=count, duration_s=(decoded[-1]["source_timestamp"] - decoded[0]["source_timestamp"])/1e6,
                  independent_markers_per_frame=dict(Counter(len(f["independent_markers"]) for f in decoded)),
                  rigid_bodies_per_frame=dict(Counter(len(f["rigid_bodies"]) for f in decoded)),
                  custom_skeletons_per_frame=dict(Counter(len(f["custom_skeletons"]) for f in decoded)),
                  hand_observed_markers_per_asset_frame=dict(Counter(len(h["observed_markers"])
                        for f in decoded for h in f["custom_skeletons"])),
                  skeleton_space=metadata["skeleton_space"], derived_geometry=dict(derived))
    for name, errors in (("hand_marker_error", hand_errors), ("rigid_marker_error", rigid_errors)):
        if errors:
            report[name] = dict(unit=metadata["unit"], samples=len(errors),
                               median=float(np.median(errors)), maximum=max(errors))
    return AssetRecording(metadata, decoded, report)


def convert_fmdata(path, output, up_axis="unknown"):
    output = Path(output).expanduser().resolve()
    if output.exists():
        raise FileExistsError(f"输出目录已存在，不覆盖：{output}")
    if up_axis not in ("unknown", "Y", "Z"):
        raise ValueError("up_axis 需要 unknown、Y 或 Z")
    recording = read_fmdata(path)  # Validate everything before creating output.
    recording.metadata["up_axis"] = up_axis
    output.mkdir(parents=True, exist_ok=False)
    with (output / "mocap_raw.jsonl").open("x", encoding="utf-8") as stream:
        first = recording.frames[0]["source_timestamp"]
        for frame in recording.frames:
            record = dict(source="mocap", received_monotonic_ns=(frame["source_timestamp"]-first)*1000,
                          timestamp_basis="fmdata_source_elapsed", data=frame)
            stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
    for name, value in (("metadata.json", recording.metadata), ("conversion_report.json", recording.report)):
        (output / name).write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description="将已验证的 Motar fmdata 刚体/灵巧手录制转换为动捕回放会话")
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path, help="新的会话目录（不覆盖已有目录）")
    parser.add_argument("--up-axis", choices=("Y", "Z"), default="unknown", help="仅填写已确认的向上轴；默认 unknown")
    args = parser.parse_args(argv)
    try:
        output = convert_fmdata(args.input, args.output, args.up_axis)
    except (OSError, ValueError, struct.error) as exc:
        parser.exit(1, f"转换失败：{exc}\n")
    report = json.loads((output / "conversion_report.json").read_text())
    print(f"转换完成：{output}\n{report['frame_count']} 帧，{report['duration_s']:.6f} 秒；骨架坐标 {report['skeleton_space']}")
    print(f"回放：python3 workflow/display/mocap.py --input {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
