"""Calibrated, offline RM65 wrist IK; never imports a device SDK."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import time

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation

from modules.common.paths import OUTPUT_ROOT
from modules.retargeting.fzmotion_hand import UNIT_SCALE, extract_hand, sha256
from modules.retargeting.fzmotion_gaia import sample_indices

PROJECT = Path.home() / '文档/RMRobotProject'
MODEL = PROJECT / 'workflow/output/gaia_tool_urdf/rm65b_gaia20_fitted_preview.urdf'
ARM_NAMES = tuple(f'joint{i}' for i in range(1, 7))
SEED = np.array([.0116588, -.0148528, .9682912, -.0228289, .6174626, .0177675])


def validate_transform(value):
    pose = np.asarray(value, dtype=float)
    if (pose.shape != (4, 4) or not np.isfinite(pose).all()
            or not np.allclose(pose[3], [0, 0, 0, 1], atol=1e-8)
            or not np.allclose(pose[:3, :3].T @ pose[:3, :3], np.eye(3), atol=1e-6)
            or not np.isclose(np.linalg.det(pose[:3, :3]), 1, atol=1e-6)):
        raise ValueError('需要平移单位为米的有效 SE(3) 矩阵')
    return pose


def load_calibration(path):
    record = json.loads(Path(path).read_text())
    if record.get('data_source') != 'hardware' or record.get('transform_translation_unit') != 'm':
        raise ValueError('标定文件必须是 hardware 实测结果，矩阵平移单位为 m')
    return validate_transform(record['T_base_mocap']), record


def read_wrist_recording(session, unit, hand_name):
    if unit not in UNIT_SCALE:
        raise ValueError('原始动捕位置单位必须指定为 mm/cm/m')
    session = Path(session).expanduser().resolve()
    meta_path = session / 'metadata.json'
    metadata = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    declared = metadata.get('coordinate_unit', 'unknown')
    if declared not in ('unknown', unit):
        raise ValueError(f'指定单位 {unit} 与元数据单位 {declared} 不一致')
    space = metadata.get('skeleton_space')
    space = space if space in ('world', 'local') else None
    stamps, numbers, positions, rotations, valid, statuses = [], [], [], [], [], []
    object_positions, object_rotations, rigid_ids, palms = [], [], set(), []
    source = session / 'mocap_raw.jsonl'
    with source.open() as stream:
        for line in stream:
            row = json.loads(line)
            stamp = int(row['received_monotonic_ns'])
            if stamps and stamp <= stamps[-1]:
                raise ValueError('动捕接收时间必须严格递增')
            stamps.append(stamp)
            frame = row['data']
            numbers.append(int(frame['frame_number']))
            try:
                hands = [h for h in frame.get('custom_skeletons', ())
                         if h.get('name') == hand_name and h.get('type') == 1]
                if len(hands) != 1:
                    raise ValueError(f'需要唯一的右手资产 {hand_name}')
                roots = [b for b in hands[0]['bones'] if b['id'] == 0 and b['name'] == 'RightHand']
                if len(roots) != 1 or roots[0]['confidence'] <= 0:
                    raise ValueError('手腕根节点缺失或置信度无效')
                root = roots[0]
                p = np.array([root[k] for k in 'xyz'], dtype=float) * UNIT_SCALE[unit]
                q = np.array([root[k] for k in ('qx', 'qy', 'qz', 'qw')], dtype=float)
                if not np.isfinite(p).all() or not np.isfinite(q).all() or np.linalg.norm(q) < 1e-8:
                    raise ValueError('手腕位置或四元数无效')
                positions.append(p); rotations.append(Rotation.from_quat(q).as_matrix())
                valid.append(True); statuses.append('ok')
            except (ValueError, KeyError, TypeError) as error:
                positions.append(np.full(3, np.nan)); rotations.append(np.full((3, 3), np.nan))
                valid.append(False); statuses.append(str(error))
            bodies = [b for b in frame.get('rigid_bodies', ()) if b.get('name') == 'Rigid1']
            if len(bodies) == 1 and bodies[0].get('is_tracked'):
                b = bodies[0]
                try:
                    p = np.array([b[k] for k in 'xyz'], dtype=float) * UNIT_SCALE[unit]
                    q = np.array([b[k] for k in ('qx', 'qy', 'qz', 'qw')], dtype=float)
                    if not np.isfinite(p).all() or not np.isfinite(q).all() or np.linalg.norm(q) < 1e-8:
                        raise ValueError('无效刚体位姿')
                    object_positions.append(p); object_rotations.append(Rotation.from_quat(q).as_matrix())
                    rigid_ids.add(b['id'])
                except (ValueError, KeyError, TypeError):
                    object_positions.append(np.full(3, np.nan)); object_rotations.append(np.full((3, 3), np.nan))
            else:
                object_positions.append(np.full(3, np.nan)); object_rotations.append(np.full((3, 3), np.nan))
            if len(palms) < 20 and len(hands) == 1:
                try:
                    hand = extract_hand(frame, unit, hand_name, space)
                    palms.append(hand['points'][[0, 5, 9, 13, 17]])
                except (ValueError, KeyError, TypeError):
                    pass
    if not stamps:
        raise ValueError('动捕记录为空')
    stamps = np.asarray(stamps, dtype=np.int64)
    return dict(session=session, source=source, metadata=metadata,
                times=(stamps-stamps[0])/1e9, receipt_monotonic_ns=stamps,
                frame_numbers=np.asarray(numbers), positions_m=np.asarray(positions),
                rotations=np.asarray(rotations), valid=np.asarray(valid), statuses=np.asarray(statuses),
                object_positions_m=np.asarray(object_positions), object_rotations=np.asarray(object_rotations),
                rigid_ids=sorted(rigid_ids), palm_samples=np.asarray(palms))


def palm_frame(points):
    across = points[1]-points[-1]
    length = np.linalg.norm(across)
    if length < 1e-6:
        raise ValueError('掌部左右基准退化')
    across = across/length
    forward = points[1:].mean(axis=0)-points[0]
    forward = forward-np.dot(forward, across)*across
    length = np.linalg.norm(forward)
    if length < 1e-6:
        raise ValueError('掌部前后基准退化')
    forward = forward/length
    return np.column_stack((across, forward, np.cross(across, forward)))


def transform_wrist(positions, rotations, transform, hand_alignment):
    transform = validate_transform(transform)
    return (positions @ transform[:3, :3].T + transform[:3, 3],
            transform[:3, :3] @ rotations @ hand_alignment)


class ArmIK:
    def __init__(self, model):
        import mujoco
        self.mj = mujoco
        self.model, self.data = model, mujoco.MjData(model)
        ids = np.array([model.joint(name).id for name in ARM_NAMES])
        self.addresses = model.jnt_qposadr[ids]
        self.bounds = model.jnt_range[ids].T.copy()
        self.wrist_id = model.body('right_base_link').id

    def forward(self, angles):
        self.data.qpos[:] = self.model.qpos0
        self.data.qpos[self.addresses] = angles
        self.mj.mj_kinematics(self.model, self.data)
        return (self.data.xpos[self.wrist_id].copy(),
                self.data.xmat[self.wrist_id].reshape(3, 3).copy())

    def alignment(self, human_palms):
        if len(human_palms) == 0:
            raise ValueError('没有可验证的完整人手帧，无法确定固定掌部朝向对应')
        self.forward(np.clip(SEED, *self.bounds))
        p = self.data.xpos[self.wrist_id]
        r = self.data.xmat[self.wrist_id].reshape(3, 3)
        knuckles = np.stack([self.data.xpos[self.model.body(f'right_{f}_link_1').id]
                             for f in ('index', 'middle', 'ring', 'little')])
        robot = np.vstack((np.zeros(3), (knuckles-p) @ r))
        return palm_frame(np.median(human_palms, axis=0)) @ palm_frame(robot).T

    def solve(self, position, rotation, seed):
        def residual(q):
            p, r = self.forward(q)
            return np.r_[p-position, .12*Rotation.from_matrix(rotation.T @ r).as_rotvec()]
        solution = least_squares(residual, np.clip(seed, *self.bounds), bounds=self.bounds,
                                 max_nfev=100, ftol=1e-9, xtol=1e-9, gtol=1e-9)
        q = solution.x.copy()
        # Pick an equivalent revolute representation close to the preceding frame.
        for j in range(6):
            candidates = q[j] + 2*np.pi*np.arange(-2, 3)
            candidates = candidates[(candidates >= self.bounds[0, j]) & (candidates <= self.bounds[1, j])]
            q[j] = candidates[np.argmin(np.abs(candidates-seed[j]))]
        p, r = self.forward(q)
        return dict(angles=q, position_m=p, rotation=r,
                    position_error_mm=float(np.linalg.norm(p-position)*1000),
                    orientation_error_deg=float(np.degrees(Rotation.from_matrix(rotation.T @ r).magnitude())),
                    solver_success=bool(solution.success), evaluations=solution.nfev)


def valid_intervals(times, valid):
    intervals = []
    indices = np.flatnonzero(valid)
    if not len(indices):
        return intervals
    groups = np.split(indices, np.flatnonzero(np.diff(indices) != 1)+1)
    for group in groups:
        start, end = float(times[group[0]]), float(times[group[-1]])
        intervals.append(dict(start_s=start, end_s=end, duration_s=end-start, frames=len(group)))
    return intervals


def solve_recording(recording, calibration, calibration_record, model_path, output, *, fps=20.,
                    max_position_error_mm=1., max_orientation_error_deg=1., progress=None):
    import mujoco
    output = Path(output).expanduser().resolve()
    if output.exists() or output.is_relative_to(recording['session']):
        raise ValueError('输出必须是原始会话之外的新目录')
    model = mujoco.MjModel.from_xml_path(str(Path(model_path).resolve()))
    ik = ArmIK(model)
    alignment = ik.alignment(recording['palm_samples'])
    indices = sample_indices(recording['times'], fps)
    times = recording['times'][indices]
    observed = recording['valid'][indices]
    positions, rotations = transform_wrist(recording['positions_m'][indices],
        recording['rotations'][indices], calibration, alignment)
    n = len(times)
    angles, candidates = np.full((n, 6), np.nan), np.full((n, 6), np.nan)
    actual_p, actual_r = np.full((n, 3), np.nan), np.full((n, 3, 3), np.nan)
    errors = np.full((n, 2), np.nan)
    valid = np.zeros(n, dtype=bool)
    statuses = []
    seed = np.clip(SEED, *ik.bounds)
    for i in range(n):
        if not observed[i]:
            statuses.append('invalid_observation: '+recording['statuses'][indices[i]])
        else:
            result = ik.solve(positions[i], rotations[i], seed)
            if result['position_error_mm'] > max_position_error_mm or result['orientation_error_deg'] > max_orientation_error_deg:
                alternate = ik.solve(positions[i], rotations[i], np.clip(SEED, *ik.bounds))
                score = lambda x: x['position_error_mm']/max_position_error_mm + x['orientation_error_deg']/max_orientation_error_deg
                if score(alternate) < score(result):
                    result = alternate
            candidates[i], actual_p[i], actual_r[i] = result['angles'], result['position_m'], result['rotation']
            errors[i] = [result['position_error_mm'], result['orientation_error_deg']]
            valid[i] = (result['solver_success'] and errors[i, 0] <= max_position_error_mm
                        and errors[i, 1] <= max_orientation_error_deg)
            if valid[i]:
                angles[i] = result['angles']; seed = result['angles']
                statuses.append('ok')
            else:
                statuses.append('ik_error_or_nonconvergence')
        if progress:
            progress(i+1, n)
    held = np.tile(model.qpos0, (n, 1))
    q = np.clip(SEED, *ik.bounds)
    for i in range(n):
        if valid[i]:
            q = angles[i]
        held[i, ik.addresses] = q
    pairs = valid[1:] & valid[:-1]
    velocity = np.diff(angles, axis=0)/np.diff(times)[:, None]
    triples = pairs[1:] & pairs[:-1]
    acceleration = np.diff(velocity, axis=0)/((times[2:]-times[:-2])/2)[:, None]
    max_velocity = np.max(np.abs(velocity[pairs]), axis=0) if pairs.any() else np.full(6, np.nan)
    max_acceleration = np.max(np.abs(acceleration[triples]), axis=0) if triples.any() else np.full(6, np.nan)
    intervals = valid_intervals(times, valid)
    report = dict(session=str(recording['session']), source=str(recording['source']),
        source_sha256=sha256(recording['source']), model=str(Path(model_path).resolve()),
        model_sha256=sha256(model_path), calibration_record=calibration_record,
        calibration_independent_validation=calibration_record.get('independent_validation', {}),
        T_base_mocap=calibration.tolist(), human_to_robot_wrist_rotation=alignment.tolist(),
        source_frames=len(recording['times']), sampled_frames=n, requested_fps=fps,
        duration_s=float(recording['times'][-1]), observation_valid_frames=int(observed.sum()),
        ik_valid_frames=int(valid.sum()), ik_invalid_frames=int((~valid).sum()),
        valid_ratio=float(valid.mean()), status_counts=dict(Counter(statuses)),
        acceptance=dict(position_error_mm=max_position_error_mm, orientation_error_deg=max_orientation_error_deg),
        valid_intervals=intervals, longest_intervals=sorted(intervals, key=lambda x:x['duration_s'], reverse=True)[:10],
        valid_max_error_mm_deg=np.max(errors[valid], axis=0).tolist() if valid.any() else None,
        all_attempts_max_error_mm_deg=np.nanmax(errors, axis=0).tolist() if observed.any() else None,
        maximum_joint_velocity_deg_s=np.degrees(max_velocity).tolist(),
        maximum_joint_acceleration_deg_s2=np.degrees(max_acceleration).tolist(),
        simulation_only=True, target='recorded human wrist position and fixed palm-aligned orientation at Gaia right_base_link',
        hand_mode='model neutral; finger motion not retargeted', rigid_ids=recording['rigid_ids'],
        limits='Geometric IK only; no collision/contact checks or hardware retiming. Invalid arm angles are NaN; display_qpos holds last valid pose for visualization only.')
    output.mkdir(parents=True)
    np.savez_compressed(output/'trajectory.npz', times=times, source_indices=indices,
        frame_numbers=recording['frame_numbers'][indices], observation_valid=observed,
        valid=valid, arm_angles_rad=angles, candidate_angles_rad=candidates,
        target_positions_m=positions, target_rotations=rotations, actual_positions_m=actual_p,
        actual_rotations=actual_r, error_mm_deg=errors, display_qpos=held, statuses=np.asarray(statuses),
        arm_joint_names=np.asarray(ARM_NAMES), simulation_only=True,
        object_positions_m=recording['object_positions_m'][indices] @ calibration[:3,:3].T+calibration[:3,3],
        object_rotations=calibration[:3,:3] @ recording['object_rotations'][indices])
    (output/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    with (output/'arm_trajectory.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['time_s','source_index','valid','position_error_mm','orientation_error_deg',*ARM_NAMES])
        for i in range(n):
            writer.writerow([times[i],indices[i],int(valid[i]),*errors[i],*angles[i]])
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description='新标定下的 RM65 录制手腕离线逆解与仿真，不连接设备')
    parser.add_argument('--session', type=Path)
    parser.add_argument('--calibration', type=Path)
    parser.add_argument('--unit', choices=UNIT_SCALE)
    parser.add_argument('--hand-name', default='RightHandSys1')
    parser.add_argument('--model', type=Path, default=MODEL)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--fps', type=float, default=20.)
    parser.add_argument('--view', action='store_true', help='查看已有输出，不重新求解')
    parser.add_argument('--save-preview', type=Path, help='导出轨迹及误差检查图 PNG')
    parser.add_argument('--start', type=float, help='已有轨迹的查看起点，原录制秒数')
    parser.add_argument('--end', type=float, help='已有轨迹的查看终点，原录制秒数')
    args = parser.parse_args(argv)
    output = args.output or (OUTPUT_ROOT/'retargeting'/f'{args.session.name}_rm65_wrist' if args.session else None)
    if output is None:
        parser.error('需要 --session 或已有结果的 --output')
    try:
        if not args.view:
            if not args.session or not args.calibration or not args.unit:
                parser.error('生成轨迹需要 --session、--calibration、--unit')
            transform, record = load_calibration(args.calibration)
            record = dict(record, source_path=str(args.calibration.expanduser().resolve()), source_sha256=sha256(args.calibration))
            print('读取录制并核对手腕与掌部几何…', flush=True)
            recording = read_wrist_recording(args.session, args.unit, args.hand_name)
            last = [0.]
            def progress(done, total):
                now = time.monotonic()
                if now-last[0] >= 3 or done == total:
                    print(f'RM65 离线逆解 {done}/{total}', flush=True); last[0] = now
            report = solve_recording(recording, transform, record, args.model, output,
                                     fps=args.fps, progress=progress)
            print(f'输出：{output.resolve()}\n几何有效：{report["ik_valid_frames"]}/{report["sampled_frames"]}', flush=True)
            for interval in report['longest_intervals'][:5]:
                print(f'连续几何可达：{interval["start_s"]:.3f}–{interval["end_s"]:.3f} s', flush=True)
        if args.view or args.save_preview:
            from modules.visualization.rm65_recording import show
            show(output, args.save_preview, interactive=args.view and not args.save_preview,
                 start=args.start, end=args.end)
        return 0
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        print(f'无法生成 RM65 离线轨迹：{error}', flush=True)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
