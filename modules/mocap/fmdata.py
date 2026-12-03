"""Verified offline fmdata format and marker records."""
import argparse

from dataclasses import dataclass

import csv

import hashlib

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import json

import math

from pathlib import Path

import struct

import sys

import time

import webbrowser

import numpy as np

FORMAT_VERSION = "V100R001C01B024"
SOFTWARE_VERSION = "Motar-3.1.0.1"
from modules.common.paths import MOCAP_DATA_ROOT
DEFAULT_FILE = MOCAP_DATA_ROOT / "Data 2026-11-11 21-43-31.fmdata"

class FormatError(ValueError):
    pass

class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def unpack(self, fmt):
        layout = struct.Struct(fmt)
        if self.pos + layout.size > len(self.data):
            raise FormatError(f"数据在偏移 {self.pos} 处被截断")
        values = layout.unpack_from(self.data, self.pos)
        self.pos += layout.size
        return values

    def skip(self, count):
        if count < 0 or self.pos + count > len(self.data):
            raise FormatError(f"字段长度越界，偏移 {self.pos}，长度 {count}")
        self.pos += count

    def string(self, limit=512):
        end = self.data.find(b"\0", self.pos, min(len(self.data), self.pos + limit + 1))
        if end < 0:
            raise FormatError(f"偏移 {self.pos} 处没有有效的字符串结束符")
        try:
            value = self.data[self.pos:end].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise FormatError("文件字符串不是已支持的 UTF-8/ASCII 编码") from exc
        self.pos = end + 1
        return value

@dataclass
class Track:
    marker_id: int
    name: str
    frame_indices: np.ndarray
    positions: np.ndarray

@dataclass
class Recording:
    path: Path
    metadata: dict
    frame_numbers: np.ndarray
    timestamps_us: np.ndarray
    times_s: np.ndarray
    marker_counts: np.ndarray
    tracks: dict

    @property
    def duration(self):
        return float(self.times_s[-1])

    def summary(self):
        return {
            **{key: value for key, value in self.metadata.items() if key not in ("marker_numbers", "marker_attributes")},
            "annotated_marker_ids": sum(attrs.get("role", "unknown") != "unknown"
                                        for attrs in self.metadata.get("marker_attributes", {}).values()),
            "path": str(self.path),
            "frame_count": len(self.frame_numbers),
            "duration_s": self.duration,
            "unique_marker_ids": len(self.tracks),
            "markers_per_frame_min": int(self.marker_counts.min()),
            "markers_per_frame_max": int(self.marker_counts.max()),
            "timestamp_step_us_min": int(np.diff(self.timestamps_us).min()) if len(self.times_s) > 1 else None,
            "timestamp_step_us_max": int(np.diff(self.timestamps_us).max()) if len(self.times_s) > 1 else None,
            "longest_tracks": [
                {"id": track.marker_id, "name": track.name, "samples": len(track.frame_indices)}
                for track in sorted(self.tracks.values(), key=lambda t: len(t.frame_indices), reverse=True)[:20]
            ],
        }

def split_blocks(data):
    blocks = []
    offset = 0
    while offset < len(data):
        if offset + 4 > len(data):
            raise FormatError("文件尾部的数据块长度字段不完整")
        size = struct.unpack_from("<I", data, offset)[0]
        if not size or offset + 4 + size > len(data):
            raise FormatError(f"偏移 {offset} 的数据块长度无效：{size}")
        blocks.append((offset, size))
        offset += 4 + size
    return blocks

def parse_frame(payload, expected_frame, camera_count):
    if len(payload) < 54:
        raise FormatError("逐帧数据块过短")
    frame_number = struct.unpack_from("<I", payload)[0]
    timestamp_us = struct.unpack_from("<Q", payload, 12)[0]
    if frame_number != expected_frame:
        raise FormatError(f"帧序号不连续：预期 {expected_frame}，实际 {frame_number}")
    reader = Reader(payload)
    reader.skip(46)
    count, = reader.unpack("<I")
    if count > len(payload) // 32:
        raise FormatError(f"帧 {frame_number} 的标记点数量无效：{count}")
    markers = []
    ids = set()
    for _ in range(count):
        marker_id, x, y, z, raw_flags = reader.unpack("<IfffI")
        if marker_id in ids or not all(math.isfinite(v) for v in (x, y, z)):
            raise FormatError(f"帧 {frame_number} 包含重复 ID 或非有限坐标")
        ids.add(marker_id)
        name = reader.string()
        # This additional float is not interpreted as a physical quantity.
        auxiliary_value, observations = reader.unpack("<fI")
        if not math.isfinite(auxiliary_value) or observations > camera_count:
            raise FormatError(f"帧 {frame_number} 的标记点附加字段不兼容")
        for _ in range(observations):
            reader.string()
            reader.skip(4)  # Camera's 2D observation index.
        markers.append((marker_id, name, (x, y, z)))
    cameras, = reader.unpack("<I")
    if cameras != camera_count:
        raise FormatError(f"帧 {frame_number} 的相机数量不匹配：{cameras}/{camera_count}")
    for _ in range(cameras):
        reader.string()
        points_2d, = reader.unpack("<I")
        reader.skip(points_2d * 16)  # Four float32 fields per raw 2D point.
    rigid_bodies, = reader.unpack("<I")
    # Both supplied recordings have this fixed 192-byte pose block per rigid
    # body. Do not reinterpret rigid-body templates/poses as observed markers.
    reader.skip(rigid_bodies * 192)
    if reader.pos != len(payload):
        raise FormatError(f"帧 {frame_number} 有 {len(payload) - reader.pos} 个未识别字节，停止以避免误读")
    return frame_number, timestamp_us, markers

def load_fmdata(path):
    path = Path(path).resolve()
    data = path.read_bytes()
    blocks = split_blocks(data)
    if len(blocks) < 3:
        raise FormatError("不是已支持的完整 fmdata 录制文件")
    header_size = blocks[0][1]
    header = Reader(data[4:4 + header_size])
    names = ("format_version", "software", "recording_name", "recorded_local_time", "coordinate_space", "unit")
    metadata = {name: header.string() for name in names}
    if metadata["format_version"] != FORMAT_VERSION or metadata["software"] != SOFTWARE_VERSION:
        raise FormatError(
            f"尚未验证此文件版本：{metadata['format_version']} / {metadata['software']}；"
            f"目前仅支持 {FORMAT_VERSION} / {SOFTWARE_VERSION}"
        )
    header.skip(9)  # Reserved fields in this verified version.
    frame_count, frame_rate = header.unpack("<II")
    if not 0 < frame_rate <= 10000 or not 0 < frame_count <= len(blocks) - 2:
        raise FormatError("文件头帧数或帧率无效")
    camera_count = struct.unpack_from("<I", data, blocks[1][0] + 4)[0]
    if not 0 < camera_count < 10000:
        raise FormatError("相机配置数量无效")
    footer_offset, footer_size = blocks[-1]
    if footer_size != frame_count * 8 + 4:
        raise FormatError("帧索引表长度与文件头帧数不一致")
    indexed_count = struct.unpack_from("<I", data, len(data) - 4)[0]
    if indexed_count != frame_count:
        raise FormatError("帧索引表尾部的帧数不一致")
    offsets = np.frombuffer(data, dtype="<u8", count=frame_count, offset=footer_offset + 4)
    frame_blocks = blocks[-frame_count - 1:-1]
    if not np.array_equal(offsets, np.array([offset for offset, size in frame_blocks], dtype=np.uint64)):
        raise FormatError("帧索引表与实际数据块位置不一致")
    numbers = np.empty(frame_count, dtype=np.uint32)
    timestamps = np.empty(frame_count, dtype=np.int64)
    counts = np.empty(frame_count, dtype=np.int32)
    builders = {}
    for index, (offset, size) in enumerate(frame_blocks):
        try:
            number, stamp, markers = parse_frame(data[offset + 4:offset + 4 + size], index + 1, camera_count)
        except (FormatError, struct.error) as exc:
            raise FormatError(f"文件帧 {index + 1}、偏移 {offset}：{exc}") from exc
        if stamp > np.iinfo(np.int64).max:
            raise FormatError("帧时间戳超出范围")
        numbers[index], timestamps[index], counts[index] = number, stamp, len(markers)
        for marker_id, name, position in markers:
            if marker_id not in builders:
                builders[marker_id] = [name, [], []]
            if builders[marker_id][0] != name:
                raise FormatError(f"同一标记点 ID {marker_id} 在录制中对应了不同名称")
            builders[marker_id][1].append(index)
            builders[marker_id][2].append(position)
    if frame_count > 1 and np.any(np.diff(timestamps) <= 0):
        raise FormatError("帧时间戳没有严格递增")
    if not builders:
        raise FormatError("文件没有可绘制的散点 XYZ 记录")
    times = (timestamps - timestamps[0]).astype(np.float64) / 1_000_000
    if frame_count > 1 and not 0.5 <= (times[-1] * frame_rate / (frame_count - 1)) <= 2:
            raise FormatError("时间戳尺度与文件头帧率不一致，不能可靠回放")
    tracks = {
        marker_id: Track(marker_id, name, np.array(indices, dtype=np.int32), np.array(positions, dtype=np.float32))
        for marker_id, (name, indices, positions) in builders.items()
    }
    metadata.update({
        "frame_rate_hz": frame_rate, "camera_count": camera_count,
        "sha256": hashlib.sha256(data).hexdigest(),
        "reader_scope": "sample-validated scattered-marker block; not a vendor format specification",
        "time_basis": "relative to first frame's stored microsecond timestamp",
    })
    return Recording(path, metadata, numbers, timestamps, times, counts, tracks)

def frame_markers(recording, marker_ids, position):
    """Return observations from the latest frame at or before position only."""
    position = min(max(float(position), 0), recording.duration)
    current_frame = max(int(np.searchsorted(recording.times_s, position, side="right")) - 1, 0)
    result = {}
    for marker_id in sorted(marker_ids):
        track = recording.tracks[marker_id]
        index = int(np.searchsorted(track.frame_indices, current_frame))
        if index < len(track.frame_indices) and track.frame_indices[index] == current_frame:
            result[marker_id] = track.positions[index]
    return current_frame, result

def export_csv(recording, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["frame", "time_s", "stored_timestamp_us", "marker_id", "marker_name", "x", "y", "z", "unit"])
        # Export frame order, preserving original IDs and missing observations.
        rows = []
        for track in recording.tracks.values():
            rows.extend((int(index), track.marker_id, track.name, position) for index, position in zip(track.frame_indices, track.positions))
        rows.sort(key=lambda row: (row[0], row[1]))
        for index, marker_id, name, position in rows:
            writer.writerow([
                int(recording.frame_numbers[index]), f"{recording.times_s[index]:.6f}",
                int(recording.timestamps_us[index]), marker_id, name,
                *map(float, position), recording.metadata["unit"],
            ])

def fixed_marker_numbers(recording):
    """Bind each original ID once, independently of playback start or filters.

    Number the first frame's IDs in ascending order, then assign new numbers
    to later IDs in first-observation order (ascending ID for ties).
    """
    stored = recording.metadata.get("marker_numbers")
    if stored is not None:
        mapping = {int(marker_id): int(number) for marker_id, number in stored.items()}
        if set(mapping) != set(recording.tracks) or set(mapping.values()) != set(range(1, len(mapping) + 1)):
            raise FormatError("处理结果的固定编号映射不完整或重复")
        return mapping
    ordered_ids = sorted(recording.tracks, key=lambda marker_id: (
        int(recording.tracks[marker_id].frame_indices[0]), marker_id,
    ))
    return {marker_id: number for number, marker_id in enumerate(ordered_ids, start=1)}
