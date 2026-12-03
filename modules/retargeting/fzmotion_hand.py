"""Validate saved vendor right-hand skeletons and extract wrist-local geometry."""
import hashlib
import json
from pathlib import Path

import numpy as np

from modules.mocap.geometry import quaternion_matrix, skeleton_display, skeleton_world


UNIT_SCALE = {'mm': .001, 'cm': .01, 'm': 1.}
NODE_NAMES = ('RightHand', *(f'Thumb{i}' for i in range(1, 5)),
              *(f'Index{i}' for i in range(1, 5)), *(f'Middle{i}' for i in range(1, 5)),
              *(f'Ring{i}' for i in range(1, 5)), 'PinkyLittle',
              *(f'Pinky{i}' for i in range(1, 5)))
POINT_IDS = tuple(range(17)) + (18, 19, 20, 21)
PARENTS = (-1, 0, 1, 2, 3, 0, 5, 6, 7, 0, 9, 10, 11, 0, 13, 14, 15, 0, 17, 18, 19, 20)
STRUCTURAL_IDS = {1, 17}


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def extract_hand(data, unit, name='RightHandSys0', space=None):
    """Extract 21 points in metres; structural FK never substitutes observations.

    The vendor's Thumb1 and PinkyLittle transforms can be structural even when
    their confidence is zero. All other nodes require a positive SDK confidence
    or the existing adapter's independent current-frame marker verification.
    """
    if unit not in UNIT_SCALE:
        raise ValueError('必须确认位置单位 unit=mm/cm/m')
    if space not in (None, 'local', 'world'):
        raise ValueError('骨架坐标 space 必须是 local/world')
    hands = [s for s in data.get('custom_skeletons', ())
             if s.get('name') == name and s.get('type') == 1]
    if len(hands) != 1:
        raise ValueError(f'需要唯一的 FZMotion 右手资产 {name}，实际 {len(hands)} 套')
    source = hands[0]
    bones = source.get('bones', ())
    by_id = {b['id']: b for b in bones}
    if len(bones) != 22 or set(by_id) != set(range(22)):
        raise ValueError('需要 22 个互不重复的厂家骨架节点 ID 0..21')
    for i, expected in enumerate(NODE_NAMES):
        b = by_id[i]
        if b.get('name') != expected:
            raise ValueError(f'右手节点 {i} 必须为 {expected}')
        values = np.array([b[k] for k in ('x', 'y', 'z', 'qx', 'qy', 'qz', 'qw', 'confidence')])
        if not np.isfinite(values).all() or b['confidence'] < 0:
            raise ValueError(f'节点 {i} 包含非有限数据或无效置信度')
        if quaternion_matrix(values[3:7]) is None:
            raise ValueError(f'节点 {i} 四元数为零，无法恢复变换')
    adapted, resolved_space, warnings = skeleton_display(
        source, space or 'unknown', data.get('markers', ()), verify_standard=True)
    if space is not None and space != resolved_space:
        raise ValueError(f'指定坐标 space={space} 与当前散点证据 {resolved_space} 不一致')
    if resolved_space not in ('local', 'world'):
        raise ValueError('骨架坐标 space 未确定；请指定 --skeleton-space local/world 或提供可验证的散点')
    adapted_by_id = {b['id']: b for b in adapted['bones']}
    # Compatibility restoration handles the vendor's all-zero ParentId. Once
    # provided, any other topology must match the documented 22-node hand.
    for i in range(1, 22):
        if adapted_by_id[i]['parent_id'] != PARENTS[i]:
            raise ValueError(f'节点 {i} 的父级不符合厂家右手层级')
    for i in POINT_IDS:
        if i not in STRUCTURAL_IDS and adapted_by_id[i]['confidence'] <= 0:
            raise ValueError(f'缺少有效观测节点 {i} ({NODE_NAMES[i]})')
    candidate = dict(adapted, bones=[dict(b, confidence=1.) for b in adapted['bones']])
    poses = skeleton_world(candidate, resolved_space)
    if len(poses) != 22:
        raise ValueError('骨架变换链不完整')
    rotation, position = poses[0][1], poses[0][0]
    points = (np.stack([poses[i][0] for i in POINT_IDS]) - position) @ rotation * UNIT_SCALE[unit]
    radius = np.linalg.norm(points, axis=1).max()
    if not .02 <= radius <= .6:
        raise ValueError(f'手部长度 {radius:.4g} m 异常，请检查位置单位')
    for start in (1, 5, 9, 13, 17):
        if np.any(np.linalg.norm(np.diff(points[start:start + 4], axis=0), axis=1) < 1e-5):
            raise ValueError(f'退化骨段：21 点索引 {start} 开始的手指')
    if np.linalg.norm(np.cross(points[5], points[17])) < 1e-6:
        raise ValueError('手掌基准点退化')
    return dict(points=points, space=resolved_space,
                confidence=np.array([by_id[i]['confidence'] for i in POINT_IDS]),
                marker_verified_ids=sorted(i for i, b in adapted_by_id.items() if b.get('marker_verified')),
                inferred_structural_ids=sorted(i for i in STRUCTURAL_IDS if by_id[i]['confidence'] <= 0),
                warnings=warnings)


def load_hand_session(session, unit=None, name='RightHandSys0', space=None):
    """Preserve invalid frames as NaNs with reasons, without gap filling."""
    session = Path(session).expanduser().resolve()
    metadata_path = session / 'metadata.json'
    metadata = json.loads(metadata_path.read_text()) if metadata_path.is_file() else {}
    declared_unit = metadata.get('coordinate_unit', 'unknown')
    chosen_unit = unit or declared_unit
    if chosen_unit not in UNIT_SCALE:
        raise ValueError('元数据位置单位未知，请显式指定 --unit mm/cm/m')
    declared_space = metadata.get('skeleton_space')
    chosen_space = space or (declared_space if declared_space in ('local', 'world') else None)
    source = session / 'mocap_raw.jsonl'
    stamps, numbers, points, valid, statuses, qualities = [], [], [], [], [], []
    with source.open() as stream:
        for row, line in enumerate(stream, 1):
            record = json.loads(line)
            stamp = int(record['received_monotonic_ns'])
            if stamps and stamp <= stamps[-1]:
                raise ValueError(f'第 {row} 行接收时间未严格递增')
            stamps.append(stamp)
            numbers.append(int(record['data']['frame_number']))
            try:
                hand = extract_hand(record['data'], chosen_unit, name, chosen_space)
                points.append(hand.pop('points'))
                qualities.append(hand)
                valid.append(True)
                statuses.append('ok')
            except (ValueError, KeyError, TypeError) as exc:
                points.append(np.full((21, 3), np.nan))
                qualities.append({})
                valid.append(False)
                statuses.append(str(exc))
    if not stamps:
        raise ValueError('动捕记录为空')
    stamps = np.asarray(stamps, dtype=np.int64)
    return dict(session=session, source=source, source_sha256=sha256(source),
                metadata=metadata, unit=chosen_unit,
                unit_source='explicit --unit' if unit else 'metadata.coordinate_unit',
                skeleton_name=name, space_override=chosen_space,
                times=(stamps - stamps[0]) / 1e9, receipt_monotonic_ns=stamps,
                frame_numbers=np.asarray(numbers, dtype=np.int64), points=np.asarray(points),
                valid=np.asarray(valid), statuses=np.asarray(statuses), quality=qualities)
