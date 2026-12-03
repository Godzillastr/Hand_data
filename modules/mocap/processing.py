# -*- coding: utf-8 -*-
"""Auditable offline filtering and anatomical annotation of fmdata markers.

Original files are read only. No IDs are merged and no anatomical labels are
inferred from a point number. Parameters are initial engineering settings.
"""
import argparse
import copy
import csv
from dataclasses import dataclass
from datetime import datetime
import itertools
import json
from pathlib import Path
import sys

import numpy as np
from modules.common.paths import MOCAP_DATA_ROOT

from modules.mocap.fmdata import Recording, Track, fixed_marker_numbers, load_fmdata


ROLES = ("unknown", "fingertip", "wrist", "hand_back", "finger_segment", "reference")
FINGERS = ("thumb", "index", "middle", "ring", "little")
SEGMENTS = ("distal", "middle", "proximal", "metacarpal")
OBSERVED, REJECTED, INTERPOLATED, SMOOTHED, GEOMETRY_SUSPECT = 1, 2, 4, 8, 16
DEFAULTS = {
    "max_spike_speed_mm_s": 2500.0, "min_spike_deviation_mm": 8.0,
    "mad_multiplier": 6.0, "max_gap_s": 0.05, "max_gap_speed_mm_s": 1500.0,
    "min_cutoff_hz": 6.0, "beta": 0.02, "derivative_cutoff_hz": 1.0,
    "bidirectional": True,
}


@dataclass
class AuditTrack:
    marker_id: int
    frames: np.ndarray
    raw: np.ndarray
    filtered: np.ndarray
    flags: np.ndarray


def config_template(recording):
    numbers = fixed_marker_numbers(recording)
    return {
        "schema_version": 1,
        "source_file": recording.path.name,
        "recording_sha256": recording.metadata["sha256"],
        "note": "markers 的键是图中固定编号。修改 label/role/finger/segment；marker_id 不要修改。process=false 表示原样保留。",
        "filters": copy.deepcopy(DEFAULTS),
        "role_overrides": {
            "fingertip": {"min_cutoff_hz": 8.0, "beta": 0.025},
            "wrist": {"min_cutoff_hz": 4.0, "beta": 0.015},
            "hand_back": {"min_cutoff_hz": 4.0, "beta": 0.015},
            "reference": {"min_cutoff_hz": 2.0, "beta": 0.0},
        },
        "markers": {
            str(number): {"marker_id": marker_id, "label": "", "role": "unknown",
                          "finger": None, "segment": None, "process": True}
            for marker_id, number in numbers.items()
        },
        "rigid_groups": [],
    }


def write_template(recording, path):
    path = Path(path)
    inventory = path.with_suffix(".markers.csv")
    if path.exists() or inventory.exists():
        raise ValueError(f"配置或对应清单已存在，不覆盖：{path}")
    config = config_template(recording)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(config, stream, ensure_ascii=False, indent=2, allow_nan=False)
    with inventory.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["fixed_number", "marker_id", "name", "samples", "first_time_s", "last_time_s", "first_x", "first_y", "first_z"])
        for number, attrs in config["markers"].items():
            track = recording.tracks[attrs["marker_id"]]
            writer.writerow([number, track.marker_id, track.name, len(track.frame_indices),
                             recording.times_s[track.frame_indices[0]], recording.times_s[track.frame_indices[-1]],
                             *map(float, track.positions[0])])
    return config


def validate_parameters(values):
    if not isinstance(values, dict) or set(values) - DEFAULTS.keys():
        raise ValueError("滤波参数包含未知字段")
    for key, value in values.items():
        if key == "bidirectional":
            if type(value) is not bool:
                raise ValueError("bidirectional 必须是 true/false")
        elif type(value) not in (int, float) or not np.isfinite(value) or value < 0 or (value == 0 and key not in ("beta", "max_gap_s")):
            raise ValueError(f"滤波参数无效：{key}={value}")


def validate_config(recording, config):
    if not isinstance(config, dict) or config.get("schema_version") != 1:
        raise ValueError("不支持的点属性配置版本")
    if config.get("recording_sha256") != recording.metadata.get("sha256"):
        raise ValueError("配置对应另一份录制文件（SHA256 不匹配），请为当前文件重新生成配置")
    if recording.metadata["unit"].lower() != "mm":
        raise ValueError("目前滤波阈值按 mm 设置，仅处理单位为 mm 的文件")
    validate_parameters(config.get("filters", {}))
    overrides = config.get("role_overrides", {})
    if not isinstance(overrides, dict) or set(overrides) - set(ROLES):
        raise ValueError("role_overrides 中包含未知角色")
    for values in overrides.values():
        validate_parameters(values)
    numbers = fixed_marker_numbers(recording)
    markers = config.get("markers", {})
    if not isinstance(markers, dict) or set(markers) != {str(n) for n in numbers.values()}:
        raise ValueError("markers 必须完整保留所有固定编号，可将无需处理的点设置 process=false")
    for marker_id, number in numbers.items():
        attrs = markers[str(number)]
        if not isinstance(attrs, dict) or type(attrs.get("marker_id")) is not int or attrs["marker_id"] != marker_id:
            raise ValueError(f"固定编号 {number} 的原始 ID 被修改或不匹配")
        if attrs.get("role") not in ROLES or attrs.get("finger") not in (None, *FINGERS) or attrs.get("segment") not in (None, *SEGMENTS):
            raise ValueError(f"固定编号 {number} 的 role/finger/segment 无效")
        if not isinstance(attrs.get("label", ""), str) or type(attrs.get("process", True)) is not bool:
            raise ValueError(f"固定编号 {number} 的 label/process 无效")
    groups = config.get("rigid_groups", [])
    if not isinstance(groups, list):
        raise ValueError("rigid_groups 必须是列表")
    for group in groups:
        ns = group.get("numbers", []) if isinstance(group, dict) else []
        tolerance = group.get("tolerance_mm", 5) if isinstance(group, dict) else 0
        if not isinstance(ns, list) or len(ns) < 2 or any(type(n) is not int or str(n) not in markers for n in ns) or len(set(ns)) != len(ns):
            raise ValueError("刚性组至少需要两个不同的有效固定编号")
        if type(tolerance) not in (int, float) or not np.isfinite(tolerance) or tolerance <= 0:
            raise ValueError("刚性组 tolerance_mm 必须为正数")


def spike_mask(times, positions, parameters):
    """Conservatively reject isolated fast reversals, not sustained fast motion."""
    rejected = np.zeros(len(times), dtype=bool)
    if len(times) < 3:
        return rejected
    valid = np.isfinite(positions).all(axis=1)
    candidates = np.flatnonzero(valid[:-2] & valid[1:-1] & valid[2:]) + 1
    if not len(candidates):
        return rejected
    dt1 = times[candidates] - times[candidates - 1]
    dt2 = times[candidates + 1] - times[candidates]
    incoming = (positions[candidates] - positions[candidates - 1]) / dt1[:, None]
    outgoing = (positions[candidates + 1] - positions[candidates]) / dt2[:, None]
    expected = (positions[candidates - 1] * dt2[:, None] + positions[candidates + 1] * dt1[:, None]) / (dt1 + dt2)[:, None]
    residual = np.linalg.norm(positions[candidates] - expected, axis=1)
    median = float(np.median(residual))
    mad = float(np.median(np.abs(residual - median))) * 1.4826
    threshold = max(parameters["min_spike_deviation_mm"], median + parameters["mad_multiplier"] * mad)
    speed1, speed2 = np.linalg.norm(incoming, axis=1), np.linalg.norm(outgoing, axis=1)
    cosine = np.sum(incoming * outgoing, axis=1) / np.maximum(speed1 * speed2, 1e-12)
    bad = (residual > threshold) & (np.minimum(speed1, speed2) > parameters["max_spike_speed_mm_s"]) & (cosine < -0.3)
    rejected[candidates[bad]] = True
    return rejected


def fill_short_gaps(times, positions, parameters):
    filled = np.zeros(len(times), dtype=bool)
    valid = np.flatnonzero(np.isfinite(positions).all(axis=1))
    for left, right in zip(valid[:-1], valid[1:]):
        duration = times[right] - times[left]
        if right - left <= 1 or duration > parameters["max_gap_s"] + 1e-12:
            continue
        if np.linalg.norm(positions[right] - positions[left]) / duration > parameters["max_gap_speed_mm_s"]:
            continue
        weights = (times[left + 1:right] - times[left]) / duration
        positions[left + 1:right] = positions[left] + weights[:, None] * (positions[right] - positions[left])
        filled[left + 1:right] = True
    return filled


def one_euro(times, positions, parameters):
    """XYZ share a cutoff derived from smoothed vector velocity (mm/s)."""
    result = positions.copy()
    velocity = np.zeros(3)
    for i in range(1, len(times)):
        dt = times[i] - times[i - 1]
        derivative_alpha = 1 / (1 + 1 / (2 * np.pi * parameters["derivative_cutoff_hz"] * dt))
        velocity += derivative_alpha * ((positions[i] - positions[i - 1]) / dt - velocity)
        cutoff = parameters["min_cutoff_hz"] + parameters["beta"] * np.linalg.norm(velocity)
        alpha = 1 / (1 + 1 / (2 * np.pi * cutoff * dt))
        result[i] = result[i - 1] + alpha * (positions[i] - result[i - 1])
    return result


def smooth_segments(times, positions, parameters):
    valid = np.flatnonzero(np.isfinite(positions).all(axis=1))
    for segment in np.split(valid, np.flatnonzero(np.diff(valid) != 1) + 1):
        if len(segment) < 2:
            continue
        t = times[segment]
        result = one_euro(t, positions[segment], parameters)
        if parameters["bidirectional"]:
            result = one_euro(-t[::-1], result[::-1], parameters)[::-1]
        positions[segment] = result


def geometry_audit(recording, audits, config, numbering):
    """Audit confirmed rigid groups, without forcing skin markers onto a model."""
    id_by_number = {n: i for i, n in numbering.items()}
    report = []
    for group in config.get("rigid_groups", []):
        for a, b in itertools.combinations(group["numbers"], 2):
            first, second = audits[id_by_number[a]], audits[id_by_number[b]]
            frames, ia, ib = np.intersect1d(first.frames, second.frames, return_indices=True)
            finite = np.isfinite(first.filtered[ia]).all(axis=1) & np.isfinite(second.filtered[ib]).all(axis=1)
            ia, ib, frames = ia[finite], ib[finite], frames[finite]
            if len(frames) < 5:
                report.append({"numbers": [a, b], "status": "insufficient_overlap"})
                continue
            distances = np.linalg.norm(first.filtered[ia] - second.filtered[ib], axis=1)
            median = float(np.median(distances))
            mad = float(np.median(np.abs(distances - median))) * 1.4826
            threshold = max(group.get("tolerance_mm", 5), config.get("filters", {}).get("mad_multiplier", 6) * mad)
            bad = np.abs(distances - median) > threshold
            first.flags[ia[bad]] |= GEOMETRY_SUSPECT
            second.flags[ib[bad]] |= GEOMETRY_SUSPECT
            report.append({"numbers": [a, b], "median_distance_mm": median,
                           "tolerance_mm": threshold, "suspect_frames": int(bad.sum())})
    return report


def process_recording(recording, config):
    validate_config(recording, config)
    numbering = fixed_marker_numbers(recording)
    audits, tracks, per_track = {}, {}, []
    marker_counts = np.zeros(len(recording.times_s), dtype=np.int32)
    for marker_id, track in recording.tracks.items():
        attrs = config["markers"][str(numbering[marker_id])]
        parameters = {**DEFAULTS, **config.get("filters", {}), **config.get("role_overrides", {}).get(attrs["role"], {})}
        frames = np.arange(track.frame_indices[0], track.frame_indices[-1] + 1, dtype=np.int32)
        times = recording.times_s[frames]
        raw = np.full((len(frames), 3), np.nan, dtype=float)
        observed = track.frame_indices - frames[0]
        raw[observed] = track.positions
        positions = raw.copy()
        flags = np.zeros(len(frames), dtype=np.uint8)
        flags[observed] |= OBSERVED
        if attrs.get("process", True):
            rejected = spike_mask(times, raw, parameters)
            flags[rejected] |= REJECTED
            positions[rejected] = np.nan
            filled = fill_short_gaps(times, positions, parameters)
            flags[filled] |= INTERPOLATED
            smooth_segments(times, positions, parameters)
            valid = np.isfinite(positions).all(axis=1)
            flags[valid] |= SMOOTHED
        valid = np.isfinite(positions).all(axis=1)
        audits[marker_id] = AuditTrack(marker_id, frames, raw, positions, flags)
        tracks[marker_id] = Track(marker_id, track.name, frames[valid], positions[valid].astype(np.float32))
        marker_counts[frames[valid]] += 1
        corrections = np.linalg.norm(positions[observed] - raw[observed], axis=1)
        corrections = corrections[np.isfinite(corrections)]
        per_track.append({
            "number": numbering[marker_id], "marker_id": marker_id, "role": attrs["role"],
            "observed": len(observed), "rejected": int(np.count_nonzero(flags & REJECTED)),
            "interpolated": int(np.count_nonzero(flags & INTERPOLATED)),
            "missing_unfilled_inside_track": int((~valid).sum()),
            "correction_median_mm": float(np.median(corrections)) if len(corrections) else None,
            "correction_p95_mm": float(np.percentile(corrections, 95)) if len(corrections) else None,
        })
    geometry = geometry_audit(recording, audits, config, numbering)
    report = {
        "source_file": str(recording.path), "source_sha256": recording.metadata["sha256"],
        "unit": "mm", "frame_count": len(recording.times_s),
        "original_observations": int(recording.marker_counts.sum()),
        "filtered_observations": int(marker_counts.sum()),
        "rejected": sum(t["rejected"] for t in per_track),
        "interpolated": sum(t["interpolated"] for t in per_track),
        "unassigned_tracks": sum(a["role"] == "unknown" for a in config["markers"].values()),
        "geometry": geometry, "tracks": per_track,
        "scope": "offline bidirectional adaptive smoothing; only isolated spikes rejected; no cross-ID stitching; geometry flags only; parameters need task-specific validation",
    }
    metadata = {**recording.metadata,
                "marker_numbers": {str(i): n for i, n in numbering.items()},
                "marker_attributes": {str(a["marker_id"]): a for a in config["markers"].values()},
                "processed": True}
    processed = Recording(recording.path, metadata, recording.frame_numbers.copy(), recording.timestamps_us.copy(),
                          recording.times_s.copy(), marker_counts, tracks)
    return processed, audits, report


def save_result(recording, audits, report, config, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    ids = sorted(audits)
    lengths = [len(audits[i].frames) for i in ids]
    np.savez_compressed(
        output / "processed.npz", schema=np.array(1),
        source_path=np.array(str(recording.path)), metadata=np.array(json.dumps(recording.metadata, ensure_ascii=False, allow_nan=False)),
        frame_numbers=recording.frame_numbers, timestamps_us=recording.timestamps_us,
        marker_ids=np.array(ids, dtype=np.uint32), names=np.array([recording.tracks[i].name for i in ids]),
        offsets=np.concatenate(([0], np.cumsum(lengths))),
        frames=np.concatenate([audits[i].frames for i in ids]),
        raw=np.concatenate([audits[i].raw for i in ids]),
        filtered=np.concatenate([audits[i].filtered for i in ids]),
        flags=np.concatenate([audits[i].flags for i in ids]),
    )
    for filename, value in (("report.json", report), ("marker_config.json", config)):
        with (output / filename).open("x", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
    numbering = fixed_marker_numbers(recording)
    with (output / "coordinates.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["fixed_number", "marker_id", "label", "role", "finger", "segment", "frame", "time_s",
                         "raw_x", "raw_y", "raw_z", "x", "y", "z", "observed", "rejected", "interpolated", "smoothed", "geometry_suspect"])
        for marker_id in sorted(ids, key=numbering.__getitem__):
            audit = audits[marker_id]
            attrs = config["markers"][str(numbering[marker_id])]
            for frame, raw, xyz, flag in zip(audit.frames, audit.raw, audit.filtered, audit.flags):
                if not (flag & (OBSERVED | INTERPOLATED)):
                    continue
                writer.writerow([numbering[marker_id], marker_id, attrs.get("label", ""), attrs["role"], attrs.get("finger"), attrs.get("segment"),
                                 recording.frame_numbers[frame], f"{recording.times_s[frame]:.6f}",
                                 *[float(v) if np.isfinite(v) else "" for v in (*raw, *xyz)],
                                 *[int(bool(flag & bit)) for bit in (OBSERVED, REJECTED, INTERPOLATED, SMOOTHED, GEOMETRY_SUSPECT)]])


def load_processed(path):
    with np.load(path, allow_pickle=False) as data:
        if int(data["schema"]) != 1:
            raise ValueError("不支持的处理结果版本")
        metadata = json.loads(str(data["metadata"]))
        numbers = data["frame_numbers"].copy()
        timestamps = data["timestamps_us"].copy()
        times = (timestamps - timestamps[0]).astype(float) / 1_000_000
        counts = np.zeros(len(times), dtype=np.int32)
        tracks = {}
        for i, (marker_id, name) in enumerate(zip(data["marker_ids"], data["names"])):
            a, b = data["offsets"][i:i + 2]
            frames, xyz = data["frames"][a:b], data["filtered"][a:b]
            valid = np.isfinite(xyz).all(axis=1)
            frames, xyz = frames[valid].copy(), xyz[valid].astype(np.float32)
            counts[frames] += 1
            tracks[int(marker_id)] = Track(int(marker_id), str(name), frames, xyz)
        return Recording(Path(str(data["source_path"])), metadata, numbers, timestamps, times, counts, tracks)


def main():
    # 在这里设置要处理的 fmdata 文件；也可以从命令行指定。
    fmdata_path = MOCAP_DATA_ROOT / "Data 2026-11-11 21-40-01.fmdata"
    parser = argparse.ArgumentParser(description="生成点属性配置，或处理 fmdata 并导出可审计的滤波结果")
    parser.add_argument("file", type=Path, nargs="?", default=fmdata_path)
    parser.add_argument("--init-config", type=Path, help="生成未知属性模板及点清单，不覆盖已有文件")
    parser.add_argument("--config", type=Path, help="填写好的点属性 JSON")
    parser.add_argument("--output", type=Path, help="新建结果目录，不覆盖已有目录")
    args = parser.parse_args()
    if args.init_config and args.config:
        parser.error("--init-config 与 --config 二选一")
    if not args.init_config and not args.config:
        parser.error("先用 --init-config 生成配置，再用 --config 处理")
    try:
        recording = load_fmdata(args.file)
        if args.init_config:
            write_template(recording, args.init_config)
            print(f"点属性配置：{args.init_config}\n编号清单：{args.init_config.with_suffix('.markers.csv')}")
            return 0
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        processed, audits, report = process_recording(recording, config)
        output = args.output or Path("artifacts") / ("fmdata_processed_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
        save_result(processed, audits, report, config, output)
        print(f"处理完成：{output}\n跳点剔除 {report['rejected']} 个观测，补点 {report['interpolated']} 个观测。")
        print(f"尚未标注属性的轨迹：{report['unassigned_tracks']}；这些轨迹采用通用参数。")
        print(f"回放：python examples/fmdata_trajectory.py --processed \"{output / 'processed.npz'}\"")
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"处理失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
