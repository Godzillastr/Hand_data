"""Offline RM65 wrist diagnostics and MuJoCo playback, without device imports."""
import json
from pathlib import Path
import time

import numpy as np


def diagnostic_plot(output, destination):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from modules.visualization.replay import configure_fonts
    configure_fonts(plt)
    output, destination = Path(output), Path(destination)
    report = json.loads((output/'report.json').read_text())
    if destination.expanduser().resolve().is_relative_to(Path(report['session']).resolve()):
        raise ValueError('检查图不能写入原始录制目录')
    with np.load(output/'trajectory.npz', allow_pickle=False) as arrays:
        t, p, actual = arrays['times'], arrays['target_positions_m'], arrays['actual_positions_m']
        valid, errors, angles = arrays['valid'], arrays['error_mm_deg'], arrays['arm_angles_rad']
    fig = plt.figure(figsize=(13, 9), layout='constrained', facecolor='#f4f7fb')
    axes = fig.add_gridspec(2, 2)
    space = fig.add_subplot(axes[0, 0], projection='3d')
    space.plot(*p.T, color='#1d86a1', linewidth=1, label='录制手腕目标')
    if valid.any():
        space.scatter(*actual[valid].T, s=3, color='#2d9c55', label='有效逆解')
    bad = ~valid & np.isfinite(actual).all(axis=1)
    if bad.any():
        space.scatter(*actual[bad].T, s=5, color='#d85852', label='超差逆解候选')
    space.set(xlabel='基座 X (m)', ylabel='基座 Y (m)', zlabel='基座 Z (m)', title='新外参下的手腕轨迹')
    space.legend(fontsize=8)
    joints = fig.add_subplot(axes[0, 1])
    for j in range(6):
        joints.plot(t, np.degrees(angles[:, j]), label=f'J{j+1}', linewidth=1)
    joints.set(xlabel='原录制时间 (s)', ylabel='关节角 (°)', title='RM65 六轴逆解 · 无效帧留空')
    joints.legend(ncol=3, fontsize=8)
    for col, name, unit, key in ((0,'位置误差','mm','position_error_mm'),
                                (1,'朝向误差','°','orientation_error_deg')):
        ax = fig.add_subplot(axes[1, col])
        ax.plot(t, errors[:, col], color='#446a9c', linewidth=.9)
        ax.axhline(report['acceptance'][key], linestyle='--', color='#d85852', label='有效逆解门槛')
        ax.set(xlabel='原录制时间 (s)', ylabel=f'{name} ({unit})', title=f'全段{name}（含失败候选）')
        ax.set_yscale('symlog', linthresh=.1)
        ax.legend(fontsize=8)
    for ax in fig.axes[1:]:
        ax.grid(alpha=.2)
    verified = report['calibration_independent_validation'].get('passed', False)
    fig.suptitle(f'RM65 手腕离线还原 · {report["ik_valid_frames"]}/{report["sampled_frames"]} 帧几何有效\n'
                 f'标定独立验证：{"通过" if verified else "未完成"} · Gaia 手指保持中性位 · 未检查碰撞及实机时序',
                 fontsize=14)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(destination, dpi=140, facecolor=fig.get_facecolor())
    plt.close(fig)


def show(output, preview=None, *, interactive=True, start=None, end=None):
    output = Path(output).expanduser().resolve()
    if preview is not None:
        diagnostic_plot(output, preview)
        print(f'检查图：{Path(preview).resolve()}')
    if not interactive:
        return
    import mujoco
    import mujoco.viewer
    report = json.loads((output/'report.json').read_text())
    model = mujoco.MjModel.from_xml_path(report['model'])
    data = mujoco.MjData(model)
    with np.load(output/'trajectory.npz', allow_pickle=False) as stored:
        arrays = dict(stored)
    t = arrays['times']
    start, end = float(t[0] if start is None else start), float(t[-1] if end is None else end)
    if not np.isfinite([start, end]).all() or not t[0] <= start < end <= t[-1]:
        raise ValueError(f'查看区间须在 {t[0]:.3f}–{t[-1]:.3f} 秒内')
    state = dict(paused=True, position=start, speed=1.)

    def on_key(key):
        if key == 32:
            state['paused'] = not state['paused']
        elif key in (262, 263):
            state['paused'] = True
            step = 1 if key == 262 else -1
            index = np.searchsorted(t, state['position'], side='right')-1
            state['position'] = float(np.clip(t[np.clip(index+step, 0, len(t)-1)], start, end))
        elif key in (61, 45):
            state['speed'] = float(np.clip(state['speed']*(2 if key == 61 else .5), .125, 4))
        elif key in (82, 114):
            state['position'] = start

    with mujoco.viewer.launch_passive(model, data, key_callback=on_key) as viewer:
        with viewer.lock():
            viewer.cam.lookat[:] = [-.2, .1, .3]
            viewer.cam.distance, viewer.cam.azimuth, viewer.cam.elevation = 1.5, 125, -20
        last = time.monotonic()
        while viewer.is_running():
            now = time.monotonic()
            if not state['paused']:
                state['position'] = min(end, state['position']+(now-last)*state['speed'])
                if state['position'] >= end:
                    state['paused'] = True
            last = now
            index = int(np.clip(np.searchsorted(t, state['position'], side='right')-1, 0, len(t)-1))
            valid = bool(arrays['valid'][index])
            with viewer.lock():
                data.qpos[:] = arrays['display_qpos'][index]
                mujoco.mj_forward(model, data)
                scene = viewer.user_scn
                scene.ngeom = 0
                point = arrays['target_positions_m'][index]
                if np.isfinite(point).all() and scene.ngeom < scene.maxgeom:
                    color = [.1,.8,.35,1.] if valid else [1.,.15,.1,1.]
                    mujoco.mjv_initGeom(scene.geoms[scene.ngeom], mujoco.mjtGeom.mjGEOM_SPHERE,
                        np.full(3,.008), point, np.eye(3).ravel(), np.asarray(color, dtype=np.float32))
                    scene.ngeom += 1
            status = 'VALID wrist IK' if valid else 'INVALID: holding previous display pose'
            viewer.set_texts((mujoco.mjtFontScale.mjFONTSCALE_100, None,
                'OFFLINE SIMULATION\nRecorded time\nGeometry\nControls',
                f'Neutral fingers; no collision check\n{state["position"]:.2f} / {end:.2f} s ({state["speed"]:g}x)\n{status}\nSpace play/pause; arrows step; +/- speed; R restart'))
            viewer.sync()
            time.sleep(.02)
