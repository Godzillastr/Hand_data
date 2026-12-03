"""Read-only offline capture files; no device imports."""
from dataclasses import dataclass
from pathlib import Path
from bisect import bisect_right
import json
import math
import re
import numpy as np
from modules.common.paths import ROOT, COMBINED_DATA_ROOT
from modules.mocap.geometry import recording_limits, validate_assets
PROJECT_ROOT = ROOT

@dataclass
class ReplayFrame:
    adc: np.ndarray | None
    markers: tuple
    matched: bool
    delta_ms: float | None
    mocap_frame_number: int | None
    rigid_bodies: tuple = ()
    custom_skeletons: tuple = ()
    skeletons: tuple = ()

@dataclass
class Recording:
    path: Path
    metadata: dict
    frames: list
    times: np.ndarray
    means: np.ndarray
    limits: tuple

    @property
    def duration(self):
        return float(self.times[-1])

    def index_at(self, seconds):
        return max(0, min(len(self.frames) - 1, bisect_right(self.times, seconds) - 1))

def find_latest_session(root=COMBINED_DATA_ROOT):
    root = Path(root)
    candidates = [p for p in root.iterdir() if p.is_dir()
                  and (p / "paired.jsonl").is_file() and (p / "paired.jsonl").stat().st_size]
    if not candidates:
        raise FileNotFoundError(f"没有可回放的 paired.jsonl：{root}")
    dated = [p for p in candidates if re.match(r"^\d{8}_\d{6}(?:_|$)", p.name)]
    if dated:
        return max(dated, key=lambda p: p.name)
    return max(candidates, key=lambda p: (p.stat().st_mtime_ns, p.name))

def load_recording(path):
    path = Path(path).expanduser().resolve()
    source = path / "paired.jsonl" if path.is_dir() else path
    metadata_path = source.with_name("metadata.json")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.exists() else {}
    if not isinstance(metadata, dict):
        raise ValueError("metadata.json 必须是 JSON 对象")
    frames, stamps = [], []
    with source.open(encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                stamp = record["glove"]["received_monotonic_ns"]
                if not isinstance(stamp, int) or isinstance(stamp, bool) or (stamps and stamp < stamps[-1]):
                    raise ValueError("接收时间必须是按顺序排列的整数纳秒")
                adc = np.asarray(record["glove"]["data"]["adc"], dtype=float)
                if adc.shape != (45,) or not np.isfinite(adc).all() or (adc < 0).any() or (adc > 65535).any():
                    raise ValueError("需要 45 个有效的原始 ADC 值")
                matched = record["matched"]
                if not isinstance(matched, bool):
                    raise ValueError("matched 必须为布尔值")
                mocap = record.get("mocap") if matched else None
                if matched and (not isinstance(mocap, dict) or not isinstance(mocap.get("data"), dict)
                                or not isinstance(mocap["data"].get("markers"), list)):
                    raise ValueError("已匹配记录缺少有效的动捕 data.markers 列表")
                markers, ids = [], set()
                for marker in mocap["data"]["markers"] if mocap else []:
                    marker_id = marker["id"]
                    xyz = tuple(float(marker[key]) for key in ("x", "y", "z"))
                    if (not isinstance(marker_id, int) or isinstance(marker_id, bool)
                            or marker_id in ids or not all(math.isfinite(v) for v in xyz)):
                        raise ValueError("重复/无效的小球 ID 或非有限坐标")
                    ids.add(marker_id)
                    markers.append(dict(id=marker_id, name=str(marker.get("name", "")),
                                        x=xyz[0], y=xyz[1], z=xyz[2]))
                delta = record.get("delta_ms") if matched else None
                if delta is not None and not math.isfinite(float(delta)):
                    raise ValueError("无效的配对时差")
                assets = validate_assets(mocap["data"]) if mocap else ((), (), ())
                frames.append(ReplayFrame(adc, tuple(markers), matched, delta,
                                          mocap["data"].get("frame_number") if mocap else None, *assets))
                stamps.append(stamp)
            except (ValueError, TypeError, KeyError, OverflowError) as exc:
                raise ValueError(f"{source.name} 第 {line_number} 行：{exc}") from exc
    if not frames:
        raise ValueError(f"没有配对记录：{source}")
    times = np.asarray([(stamp - stamps[0]) / 1e9 for stamp in stamps])
    return _build_recording(source, metadata, frames, times)


def _input_file(path, name, fallback=None):
    path = Path(path).expanduser().resolve()
    if path.is_dir():
        candidate = path / name
        if candidate.is_file() and candidate.stat().st_size:
            return candidate
        if fallback:
            return path / fallback
        return candidate
    return path


def _metadata(source):
    path = source.with_name('metadata.json')
    value = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    if not isinstance(value, dict):
        raise ValueError('metadata.json 必须是 JSON 对象')
    return value


def _raw_records(source, source_name):
    """Accept raw records or the relevant side of an existing paired record."""
    previous = None
    with source.open(encoding='utf-8-sig') as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                if source_name in record:
                    record = record[source_name]
                if not isinstance(record, dict):
                    raise ValueError('缺少原始样本')
                stamp = record['received_monotonic_ns']
                if not isinstance(stamp, int) or isinstance(stamp, bool) or (previous is not None and stamp < previous):
                    raise ValueError('接收时间必须是顺序排列的整数纳秒')
                previous = stamp
                yield number, stamp, record['data']
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f'{source.name} 第 {number} 行：{exc}') from exc


def _build_recording(source, metadata, frames, times):
    if not frames:
        raise ValueError(f'没有可回放的记录：{source}')
    means = np.asarray([frame.adc.reshape(5, 9).mean(axis=1) for frame in frames]) if frames[0].adc is not None else np.empty((len(frames), 0))
    limits = recording_limits(frames, metadata.get("skeleton_space", "unknown"))
    return Recording(source, metadata, frames, np.asarray(times), means, limits)


def load_tactile(path):
    """Read all saved ADC frames, without requiring any mocap data."""
    source = _input_file(path, 'glove_raw.jsonl', 'paired.jsonl')
    frames, stamps = [], []
    for number, stamp, data in _raw_records(source, 'glove'):
        try:
            adc = np.asarray(data['adc'], dtype=float)
            if adc.shape != (45,) or not np.isfinite(adc).all() or (adc < 0).any() or (adc > 65535).any():
                raise ValueError('需要 45 个有效的原始 ADC 值')
            frames.append(ReplayFrame(adc, (), False, None, None))
            stamps.append(stamp)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'{source.name} 第 {number} 行：{exc}') from exc
    times = [(stamp - stamps[0]) / 1e9 for stamp in stamps]
    return _build_recording(source, _metadata(source), frames, times)


def load_mocap(path):
    """Read SDK JSONL or verified fmdata, preserving IDs and missing markers."""
    source = _input_file(path, 'mocap_raw.jsonl')
    if source.suffix.lower() == '.fmdata':
        from modules.mocap.fmdata import load_fmdata
        original = load_fmdata(source)
        grouped = [[] for _ in original.frame_numbers]
        for track in original.tracks.values():
            for index, point in zip(track.frame_indices, track.positions):
                grouped[int(index)].append(dict(id=track.marker_id, name=track.name,
                                                  x=float(point[0]), y=float(point[1]), z=float(point[2])))
        frames = [ReplayFrame(None, tuple(markers), True, None, int(number))
                  for markers, number in zip(grouped, original.frame_numbers)]
        metadata = dict(original.metadata)
        metadata['coordinate_unit'] = metadata.get('unit', 'unknown')
        return _build_recording(source, metadata, frames, original.times_s)
    frames, stamps = [], []
    for number, stamp, data in _raw_records(source, 'mocap'):
        try:
            markers, ids = [], set()
            for marker in data['markers']:
                identity = marker['id']
                xyz = [float(marker[key]) for key in ('x', 'y', 'z')]
                if not isinstance(identity, int) or isinstance(identity, bool) or identity in ids or not all(math.isfinite(v) for v in xyz):
                    raise ValueError('重复/无效的小球 ID 或非有限坐标')
                ids.add(identity)
                markers.append(dict(id=identity, name=str(marker.get('name', '')), x=xyz[0], y=xyz[1], z=xyz[2]))
            frames.append(ReplayFrame(None, tuple(markers), True, None, data.get('frame_number'),
                                      *validate_assets(data)))
            stamps.append(stamp)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f'{source.name} 第 {number} 行：{exc}') from exc
    times = [(stamp - stamps[0]) / 1e9 for stamp in stamps]
    return _build_recording(source, _metadata(source), frames, times)
