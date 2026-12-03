"""Offline FZMotion right-hand skeleton to Gaia AKO trajectories."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import sys
import time


def sample_indices(times, fps):
    import numpy as np
    if not np.isfinite(fps) or not 1 <= fps <= 120:
        raise ValueError('输出 fps 必须在 1 到 120 之间')
    times = np.asarray(times)
    if not len(times) or not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
        raise ValueError('采样时间必须有限、非空且严格递增')
    indices = [0]
    while True:
        # Choose relative to the last real sample, not a nominal grid: receipt
        # jitter must not create adjacent samples only a few milliseconds apart.
        following = int(np.searchsorted(times, times[indices[-1]] + 1. / fps - 1e-12))
        if following >= len(times):
            break
        indices.append(following)
    # Preserve the recording endpoint; only this final interval may be shorter.
    if indices[-1] != len(times) - 1:
        indices.append(len(times) - 1)
    return np.asarray(indices, dtype=np.int64)


def inspect_session(session):
    """Inspect raw schema and unit declarations without importing the solver."""
    from modules.retargeting.fzmotion_hand import sha256
    session = Path(session).expanduser().resolve()
    metadata = session / 'metadata.json'
    meta = json.loads(metadata.read_text()) if metadata.is_file() else {}
    source = session / 'mocap_raw.jsonl'
    first = last = None
    count, hands = 0, {}
    with source.open() as stream:
        for line in stream:
            row = json.loads(line)
            stamp = int(row['received_monotonic_ns'])
            if last is not None and stamp <= last:
                raise ValueError('接收时间未严格递增')
            first = stamp if first is None else first
            last = stamp
            count += 1
            for hand in row['data'].get('custom_skeletons', ()):
                if hand.get('type') == 1:
                    info = hands.setdefault(hand['name'], dict(nodes=len(hand['bones']), frames=0,
                                                              root=hand['bones'][0]['name']))
                    info['frames'] += 1
    if not count:
        raise ValueError('动捕记录为空')
    return dict(session=str(session), frames=count, duration_s=(last - first) / 1e9,
                unit=meta.get('coordinate_unit', 'unknown'),
                skeleton_space=meta.get('skeleton_space', 'unknown'), hands=hands,
                source_sha256=sha256(source))


def _json_default(value):
    return value.tolist() if hasattr(value, 'tolist') else str(value)


def retarget_recording(recording, output, fps=20., scale=None, max_frames=None, smooth=1., progress=None,
                       source_indices=None):
    """Retarget real sampled observations; retain every invalid sample as NaNs."""
    import numpy as np
    output = Path(output).expanduser().resolve()
    if output.is_relative_to(recording['session']):
        raise ValueError('输出不能写入原始 source 会话目录')
    if output.exists():
        raise ValueError(f'输出目录已存在，请使用新的 --output：{output}')
    if source_indices is None:
        indices = sample_indices(recording['times'], fps)
    else:
        indices = np.asarray(source_indices)
        if (indices.ndim != 1 or len(indices) == 0 or indices.dtype.kind not in 'iu'
                or indices[0] < 0 or indices[-1] >= len(recording['times'])
                or np.any(np.diff(indices.astype(np.int64)) <= 0)):
            raise ValueError('source_indices 必须是原文件范围内严格递增的整数索引')
        indices = indices.astype(np.int64)
    if max_frames is not None:
        if max_frames < 1:
            raise ValueError('max_frames 必须为正整数')
        indices = indices[:max_frames]
    if scale is not None and (not np.isfinite(scale) or scale <= 0):
        raise ValueError('scale 必须为有限正数')
    if not np.isfinite(smooth) or not 0 < smooth <= 1:
        raise ValueError('smooth 必须在 (0,1] 内')
    valid_sources = indices[recording['valid'][indices]]
    if not len(valid_sources):
        reasons = Counter(recording['statuses'][indices])
        raise ValueError(f'没有有效右手帧：{dict(reasons)}')
    from modules.retargeting.mimic_backend import create_retargeter, UPSTREAM_REVISION
    from modules.common.trajectory_io import save_trajectory
    from modules.common.paths import DEX_SOURCE_ROOT, HAND_URDF_DIR
    from modules.retargeting.fzmotion_hand import POINT_IDS, sha256
    output.mkdir(parents=True)
    solver = create_retargeter('ako', model_dir=output / 'model', scale=1., smooth=smooth)
    from mimic_retargeter_lab.types import HandLandmark as LM
    from mimic_retargeter_lab.utils import align_pcloud_kabsch_umeyama
    palm_lms = (LM.WRIST, LM.INDEX_BASE, LM.PINKY_BASE)
    tip_lms = (LM.THUMB_TIP, LM.INDEX_TIP, LM.MIDDLE_TIP, LM.RING_TIP, LM.PINKY_TIP)
    dp_lms = (LM.THUMB_DP, LM.INDEX_DP, LM.MIDDLE_DP, LM.RING_DP, LM.PINKY_DP)
    tip_indices = [4, 8, 12, 16, 20]
    dp_indices = [3, 7, 11, 15, 19]
    calibration_index = int(valid_sources[0])
    human_palm = recording['points'][calibration_index, [0, 5, 17]]
    neutral = solver.hand.get_neutral_qpos_pose()
    robot_lms = solver.hand.get_landmarks(neutral)
    robot_palm = np.stack([robot_lms[lm] for lm in palm_lms])
    pairs = [(0, 1), (0, 2), (1, 2)]
    ratios = [np.linalg.norm(robot_palm[a] - robot_palm[b]) /
              np.linalg.norm(human_palm[a] - human_palm[b]) for a, b in pairs]
    chosen_scale = float(np.median(ratios) if scale is None else scale)
    if not .1 <= chosen_scale <= 10:
        raise ValueError(f'标定尺度 {chosen_scale:.4g} 异常，请检查单位和手掌节点')
    # Public AKO parameter, fixed for the whole recording. Preserve upstream
    # wrist/pinch/orientation losses and its per-frame proper palm alignment.
    solver.backend.precomputed_scale = chosen_scale
    solver.config['precomputed_scale'] = chosen_scale
    count = len(indices)
    angles = np.full((count, 20), np.nan)
    controls = np.full((count, 16), np.nan)
    targets = np.full((count, 21, 3), np.nan)
    valid = np.zeros(count, dtype=bool)
    statuses = []
    solve_ms = np.full(count, np.nan)
    tip_error = np.full((count, 5), np.nan)
    direction_error = np.full((count, 5), np.nan)
    pinch_error = np.full((count, 4), np.nan)
    solver_status = np.full(count, -1, dtype=int)
    control_columns = [solver.joint_names.index(name) for name in solver.actuated_joint_names]
    previous_source_index = -1
    for n, idx in enumerate(indices):
        if not recording['valid'][idx]:
            statuses.append('invalid_observation: ' + recording['statuses'][idx])
            solver.reset()
            previous_source_index = int(idx)
            if progress:
                progress(n + 1, count)
            continue
        if not recording['valid'][previous_source_index + 1:idx].all():
            solver.reset()
        previous_source_index = int(idx)
        points = recording['points'][idx]
        before = solver.hand.get_landmarks(np.asarray(solver.backend._qpos_prev))
        aligned, _, _ = align_pcloud_kabsch_umeyama(
            points=points, source_landmarks=points[[0, 5, 17]],
            target_landmarks=np.stack([before[lm] for lm in palm_lms]),
            precomputed_scale=chosen_scale)
        # AKO compares wrist-relative vectors, so display/diagnostics use the
        # same relative targets rather than the translated palm-fit centroid.
        targets[n] = aligned - aligned[0] + before[LM.WRIST]
        try:
            qpos = solver(points)
            info = solver.last_info
            solve_ms[n] = info['solve_time_ms']
            solver_status[n] = info['solver_status']
            if not info['solver_success']:
                raise ValueError(f'SLSQP status {info["solver_status"]}')
            actual = solver.hand.get_landmarks(qpos)
            tips = np.stack([actual[lm] for lm in tip_lms])
            distal = tips - np.stack([actual[lm] for lm in dp_lms])
            wanted = targets[n, tip_indices] - targets[n, dp_indices]
            cosine = np.sum(distal * wanted, axis=1) / (
                np.linalg.norm(distal, axis=1) * np.linalg.norm(wanted, axis=1))
            direction_error[n] = np.degrees(np.arccos(np.clip(cosine, -1, 1)))
            tip_error[n] = np.linalg.norm(tips - actual[LM.WRIST] -
                                          (aligned[tip_indices] - aligned[0]), axis=1)
            pinch_error[n] = np.abs(np.linalg.norm(tips[1:] - tips[:1], axis=1) -
                                    np.linalg.norm(aligned[tip_indices[1:]] - aligned[tip_indices[:1]], axis=1))
            angles[n], controls[n] = qpos, qpos[control_columns]
            valid[n] = True
            statuses.append('ok')
        except (ValueError, RuntimeError) as exc:
            statuses.append('solver_failed: ' + str(exc))
            solver.reset()
        if progress:
            progress(n + 1, count)
    times = recording['times'][indices]
    numbers = recording['frame_numbers'][indices]
    source_points = recording['points'][indices]
    confidence = np.stack([recording['quality'][i].get('confidence', np.full(21, np.nan)) for i in indices])
    manifest = dict(
        algorithm='mimic AKO', handedness='right', orientation_objective=True,
        upstream_revision=UPSTREAM_REVISION,
        upstream_repository='https://github.com/mimicrobotics/mimic_retargeter_lab',
        paper='https://arxiv.org/abs/2506.09384',
        session=str(recording['session']), source=str(recording['source']),
        source_sha256=recording['source_sha256'], skeleton_name=recording['skeleton_name'],
        unit=recording['unit'], unit_source=recording['unit_source'],
        units=dict(position='m', angle='rad', time='s', direction_error='deg'),
        point_node_ids=list(POINT_IDS), inferred_structural_ids=[1, 17],
        structural_note='Thumb1 and PinkyLittle transforms are structural FK, not independent observations.',
        sampled_quality=[recording['quality'][i] for i in indices],
        coordinate_system='wrist-local metres; upstream proper palm alignment to Gaia each frame',
        scale=chosen_scale, scale_mode='fixed palm median distance ratio' if scale is None else 'explicit fixed scale',
        calibration_source_index=calibration_index, calibration_palm_ratios=ratios,
        method_config=solver.config, smoothing_alpha=smooth,
        joint_names=solver.joint_names, control_names=solver.actuated_joint_names,
        joint_limits_rad=solver.joint_limits, joint_map=solver.hand.joint_map,
        urdf=str(HAND_URDF_DIR / 'gaia_hand/gaiahand20_right.urdf'),
        urdf_sha256=sha256(HAND_URDF_DIR / 'gaia_hand/gaiahand20_right.urdf'),
        tip_offsets_m=solver.hand.tip_offsets,
        landmark_definition='distal mesh tip proxies; contact offsets uncalibrated',
        timestamp_meaning='host monotonic receipt relative to first raw frame; not camera acquisition time',
        sample_fps=fps, source_frames=len(recording['times']), sampled_frames=count,
        valid_frames=int(valid.sum()), invalid_frames=int((~valid).sum()),
        invalid_status_counts=dict(Counter(statuses[i] for i in range(count) if not valid[i])),
        invalid_policy='NaN angles; reset warm start after missing observations/failed solves; no interpolation.',
        metric_note='Unweighted geometry diagnostics against aligned scaled human points, not AKO loss or measured contact accuracy.',
        mean_tip_error_mm=float(np.mean(tip_error[valid]) * 1000) if valid.any() else None,
        mean_direction_error_deg=float(np.mean(direction_error[valid])) if valid.any() else None,
        mean_pinch_distance_error_mm=float(np.mean(pinch_error[valid]) * 1000) if valid.any() else None,
    )
    result = dict(times=times, frame_numbers=numbers, source_indices=indices,
                  receipt_monotonic_ns=recording['receipt_monotonic_ns'][indices],
                  human_points=source_points, targets=targets, confidence=confidence,
                  observation_valid=recording['valid'][indices], valid=valid,
                  angles=angles, controls=controls, statuses=np.asarray(statuses),
                  solve_time_ms=solve_ms, solver_status=solver_status,
                  tip_error_m=tip_error, direction_error_deg=direction_error,
                  pinch_distance_error_m=pinch_error)
    np.savez_compressed(output / 'trajectory.npz', **result)
    with (output / 'gaia_right.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['time_s', 'source_index', 'source_frame', 'valid', 'status',
                         'mean_tip_error_mm', 'mean_direction_error_deg', 'solver_status'] + solver.joint_names)
        for n in range(count):
            writer.writerow([times[n], indices[n], numbers[n], int(valid[n]), statuses[n],
                             float(np.mean(tip_error[n]) * 1000), float(np.mean(direction_error[n])),
                             solver_status[n], *angles[n]])
    (output / 'manifest.json').write_text(json.dumps(manifest, default=_json_default, ensure_ascii=False, indent=2) + '\n')
    if valid.any():
        source_fps = 1. / np.median(np.diff(recording['times'])) if len(recording['times']) > 1 else fps
        meta = dict(fps=float(source_fps), hand_type='right', wrist_fixed=True,
                    frame_indices=indices[valid], source_frame_count=int(indices[-1]) + 1,
                    timestamps_s=times[valid], source_frame_numbers=numbers[valid],
                    source_input=str(recording['source']), source_sha256=recording['source_sha256'],
                    coordinate_system=manifest['coordinate_system'], scale=chosen_scale,
                    retargeting_type='MIMIC_AKO', joint_names=solver.joint_names, dof=20,
                    config_path=str(DEX_SOURCE_ROOT / 'src/dex_retargeting/configs/offline/gaia_hand_right.yml'))
        save_trajectory(output / 'human_keypoints.pkl', source_points[valid], meta)
        save_trajectory(output / 'gaia_right.pkl', source_points[valid], meta, angles[valid])
    return dict(result, manifest=manifest, output=output)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session', type=Path, help='含 mocap_raw.jsonl 的原始会话目录')
    parser.add_argument('--unit', choices=['mm', 'cm', 'm'], help='已确认的原始位置单位，未知时必须提供')
    parser.add_argument('--hand-name', default='RightHandSys0')
    parser.add_argument('--skeleton-space', choices=['local', 'world'], help='可选明确坐标模式；默认利用当前散点验证')
    parser.add_argument('--output', type=Path, help='新的输出目录；已有目录不会覆盖')
    parser.add_argument('--fps', type=float, default=20.)
    parser.add_argument('--scale', type=float, help='固定比例；默认从首个有效帧手掌几何标定')
    parser.add_argument('--smooth', type=float, default=1., help='输出指数平滑 alpha，默认 1，仅使用 AKO 自身时序正则')
    parser.add_argument('--max-frames', type=int, help='仅处理前 N 个采样帧，用于快速检查')
    parser.add_argument('--inspect', action='store_true', help='仅检查记录，不加载 AKO')
    parser.add_argument('--replay', action='store_true', help='回放已有输出，不重新拟合')
    parser.add_argument('--save-preview', type=Path, help='保存静态 PNG，不打开窗口')
    args = parser.parse_args(argv)
    if not args.session and (not args.replay or not args.output):
        parser.error('拟合/检查需要 --session；回放需要 --output 或 --session')
    from modules.common.paths import OUTPUT_ROOT
    output = (args.output or OUTPUT_ROOT / 'retargeting' / f'{args.session.name}_gaia_right_ako').expanduser().resolve()
    try:
        if args.inspect:
            print(json.dumps(inspect_session(args.session), ensure_ascii=False, indent=2))
            return 0
        if args.replay:
            manifest = json.loads((output / 'manifest.json').read_text())
        else:
            from modules.retargeting.fzmotion_hand import load_hand_session
            recording = load_hand_session(args.session, args.unit, args.hand_name, args.skeleton_space)
            last_report = [0.]
            def report(done, total):
                now = time.monotonic()
                if now - last_report[0] > 2 or done == total:
                    print(f'AKO 离线重定向：{done}/{total}', flush=True)
                    last_report[0] = now
            result = retarget_recording(recording, output, args.fps, args.scale,
                                        args.max_frames, args.smooth, report)
            manifest = result['manifest']
            print(f'输出：{output}\n有效帧：{manifest["valid_frames"]}/{manifest["sampled_frames"]}；'
                  f'固定比例：{manifest["scale"]:.4f}；平均指尖误差：{manifest["mean_tip_error_mm"]} mm')
        if args.replay or args.save_preview:
            if args.save_preview:
                preview = args.save_preview.expanduser().resolve()
                if preview.is_relative_to(Path(manifest['session']).resolve()):
                    raise ValueError('预览不能写入原始会话目录')
                if preview.suffix.lower() != '.png':
                    raise ValueError('--save-preview 必须使用 .png 扩展名')
            from modules.visualization.fzmotion_gaia import show_trajectory
            show_trajectory(output, args.save_preview)
        return 0 if manifest['valid_frames'] else 1
    except (OSError, ValueError, KeyError, RuntimeError, ImportError) as exc:
        print(f'无法完成 FZMotion → Gaia AKO：{exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
