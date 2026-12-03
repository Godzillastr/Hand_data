"""Send saved Gaia AKO poses on their original timeline with the HandSDK.

All homing code and calls live explicitly in replay_gaia_ako.ipynb.
This module and its CLI send positions only; use that notebook for the full
mechanical-zero → trajectory → software-zero workflow.

In hand_test.ipynb, after connecting/enabling the existing right hand:
    from replay_gaia_ako import replay_on_hand
    result = replay_on_hand(hand)

Offline validation:
    python replay_gaia_ako.py --dry-run

Standalone sending (GaiaHand environment, same SLCAN settings as hand_test):
    python replay_gaia_ako.py
"""
import argparse
import json
import math
from pathlib import Path
import sys
import time

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRAJECTORY = ROOT / 'output/retargeting/20261116_161749_948858866_gaia_right_ako'
SDK_JOINT_NAMES = tuple(f'right_{finger}_joint_{i}'
                        for finger, count in (('thumb', 4), ('index', 3), ('middle', 3), ('ring', 3), ('little', 3))
                        for i in range(1, count + 1))


def load_trajectory(trajectory_dir=DEFAULT_TRAJECTORY):
    """Validate before any SDK import/connection; return radians in SDK order."""
    directory = Path(trajectory_dir).expanduser().resolve()
    manifest = json.loads((directory / 'manifest.json').read_text())
    if manifest.get('handedness') != 'right':
        raise ValueError('轨迹必须是 Gaia 右手')
    units = manifest.get('units', {})
    if units.get('angle') != 'rad' or units.get('time') != 's':
        raise ValueError('轨迹必须使用弧度 rad 和秒 s')
    names = manifest.get('control_names', [])
    if len(names) != 16 or len(set(names)) != 16 or set(names) != set(SDK_JOINT_NAMES):
        raise ValueError('control_names 必须包含完整、互不重复的 16 个 Gaia 右手主动关节')
    with np.load(directory / 'trajectory.npz', allow_pickle=False) as source:
        times = np.array(source['times'], dtype=float)
        controls = np.array(source['controls'], dtype=float)
        valid = np.array(source['valid'])
        frames = np.array(source['frame_numbers'])
    count = len(times) if times.ndim == 1 else 0
    if (not count or not np.isfinite(times).all() or times[0] < 0
            or np.any(np.diff(times) <= 0)):
        raise ValueError('时间戳必须非空、有限、非负并严格递增')
    if controls.shape != (count, 16) or valid.shape != (count,) or valid.dtype.kind != 'b' or frames.shape != (count,):
        raise ValueError('轨迹时间、16 关节角、有效状态和来源帧号形状不一致')
    if not valid.any() or not np.isfinite(controls[valid]).all():
        raise ValueError('轨迹没有可发送的有限有效关节角')
    columns = [names.index(name) for name in SDK_JOINT_NAMES]
    positions = controls[:, columns]
    full_names = manifest.get('joint_names', [])
    limits = np.asarray(manifest.get('joint_limits_rad', []), dtype=float)
    if (len(set(full_names)) != len(full_names) or not set(SDK_JOINT_NAMES) <= set(full_names)
            or limits.shape != (len(full_names), 2) or not np.isfinite(limits).all()
            or np.any(limits[:, 0] > limits[:, 1])):
        raise ValueError('manifest 缺少对应关节的有效弧度限位')
    active_limits = limits[[full_names.index(name) for name in SDK_JOINT_NAMES]]
    if (np.any(positions[valid] < active_limits[:, 0] - 1e-7)
            or np.any(positions[valid] > active_limits[:, 1] + 1e-7)):
        raise ValueError('有效帧的主动关节角超出轨迹记录的限位')
    # Even if an invalid persisted row contains finite values, it must not
    # silently become a command. Keep the missing observation explicit.
    positions[~valid] = np.nan
    return dict(directory=directory, times=times, positions=positions,
                valid=valid, frame_numbers=frames, duration_s=float(times[-1]))


def trajectory_summary(trajectory):
    valid = trajectory['valid']
    poses = trajectory['positions'][valid]
    return dict(trajectory=str(trajectory['directory']), frames=len(valid),
                valid_frames=int(valid.sum()), invalid_frames=int((~valid).sum()),
                duration_s=trajectory['duration_s'], joint_names=list(SDK_JOINT_NAMES),
                angle_unit='rad', speed=1, use_broadcast=True,
                first_positions_rad=poses[0].tolist(),
                min_positions_deg=np.degrees(poses.min(axis=0)).tolist(),
                max_positions_deg=np.degrees(poses.max(axis=0)).tolist())


def _wait_until(deadline, clock, sleep):
    while True:
        remaining = deadline - clock()
        if remaining <= 0:
            return
        sleep(min(remaining, .05))


def replay_on_hand(hand, trajectory_dir=DEFAULT_TRAJECTORY, *, clock=time.perf_counter, sleep=time.sleep):
    """Send positions only; homing and lifecycle are explicit notebook steps.

    Invalid frames hold the last command. Superseded overdue frames are skipped
    rather than building up an increasing delay. No homing is hidden here.
    """
    trajectory = load_trajectory(trajectory_dir)
    if not hand.is_connected():
        raise RuntimeError('手未连接；请先按 hand_test.ipynb 连接并使能')
    hand_type = getattr(hand, 'hand_type', None)
    if hand_type is not None and str(getattr(hand_type, 'value', hand_type)).lower() != 'gaiahand20':
        raise ValueError('需要 GaiaHand20 单手实例')
    side = getattr(hand, 'hand_side', getattr(hand, 'side', None))
    if side is not None and str(getattr(side, 'value', side)).lower() != 'right':
        raise ValueError('需要右手实例')
    times, valid = trajectory['times'], trajectory['valid']
    index = sent = skipped = 0
    maximum_lateness = 0.
    started = clock()
    while index < len(times):
        _wait_until(started + float(times[index]), clock, sleep)
        elapsed = clock() - started
        latest_due = max(index, min(len(times) - 1,
                                    int(np.searchsorted(times, elapsed + 1e-12, side='right')) - 1))
        candidates = np.flatnonzero(valid[index:latest_due + 1]) + index
        if len(candidates):
            selected = int(candidates[-1])
            skipped += len(candidates) - 1
            positions = trajectory['positions'][selected].tolist()
            maximum_lateness = max(maximum_lateness, clock() - started - float(times[selected]))
            success = hand.move_joints_pos(positions, speed=1, use_broadcast=True)
            if not success:
                raise RuntimeError(f'位置指令发送失败，停止回放；采样索引 {selected}，'
                                   f'来源帧 {trajectory["frame_numbers"][selected]}')
            sent += 1
        index = latest_due + 1
    # Includes trailing invalid frames and any initial gap from t=0. The saved
    # recording endpoint is kept even when it has no new command to send.
    _wait_until(started + trajectory['duration_s'], clock, sleep)
    return dict(duration_s=trajectory['duration_s'], elapsed_s=clock() - started,
                sent_frames=sent, invalid_frames=int((~valid).sum()),
                skipped_late_frames=int(skipped), max_lateness_s=max(0., maximum_lateness))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--trajectory', type=Path, default=DEFAULT_TRAJECTORY, help='已有 AKO 输出目录')
    parser.add_argument('--port', help='右手串口；省略时沿用 notebook 的自动检测')
    parser.add_argument('--dry-run', action='store_true', help='仅验证并显示指令，不加载 SDK 或等待轨迹时间')
    parser.add_argument('--settle', type=float, default=.3, help='发送后的稳定等待秒数，不计入轨迹时间')
    args = parser.parse_args(argv)
    if not math.isfinite(args.settle) or args.settle < 0:
        parser.error('--settle 必须是有限非负数')
    try:
        trajectory = load_trajectory(args.trajectory)
        if args.dry_run:
            print(json.dumps(trajectory_summary(trajectory), ensure_ascii=False, indent=2))
            return 0
        # Import only in live CLI mode. Importing/reusing the module in a
        # notebook does not create a second connection or re-enable motors.
        from hand import create_hand
        from hand.utils.serial_utils import auto_detect_gaia_ports
        port = args.port
        if not port:
            config = auto_detect_gaia_ports()
            port = config.get('right') if config else None
        if not port:
            raise RuntimeError('未检测到右手串口，请指定 --port')
        hand = create_hand('gaiahand20', 'right', port=port, use_slcan=True, has_main_board=True)
        enable_attempted = False
        try:
            if not hand.connect():
                raise RuntimeError(f'GaiaHand20 连接失败：{port}')
            if hand.config_pos_lpf_lv(device_id=255, level=3) is False:
                raise RuntimeError('电机平滑等级设置失败')
            time.sleep(.5)
            enable_attempted = True
            if not hand.enable_all_motors_broadcast(True):
                raise RuntimeError('电机使能失败')
            time.sleep(3.)
            print(f'轨迹发送：{trajectory["duration_s"]:.9f} s；'
                  f'{int(trajectory["valid"].sum())} 个有效帧；speed=1；broadcast=True', flush=True)
            result = replay_on_hand(hand, args.trajectory, clock=time.perf_counter, sleep=time.sleep)
            print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
            time.sleep(args.settle)
        finally:
            try:
                if enable_attempted and hand.is_connected():
                    hand.enable_all_motors_broadcast(False)
            finally:
                hand.close()
        return 0
    except KeyboardInterrupt:
        print('发送已中断。', file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, RuntimeError, ImportError) as exc:
        print(f'无法发送 Gaia AKO 轨迹：{exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
