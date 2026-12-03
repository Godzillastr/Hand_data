"""Compare seven Gaia retargeters on one immutable FZMotion recording."""
import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

METHODS = ('joint_angle', 'position', 'vector', 'keyvector', 'dexpilot', 'hybrid', 'ako')
LABELS = dict(joint_angle='Joint Angle', position='Position', vector='Vector',
              keyvector='Keyvector', dexpilot='DexPilot', hybrid='Hybrid', ako='AKO')
FINGERS = ('thumb', 'index', 'middle', 'ring', 'little')


def validate_methods(methods):
    methods = list(methods)
    if len(methods) != 7 or len(set(methods)) != 7 or set(methods) != set(METHODS):
        raise ValueError('请选择七种互不重复的方法：' + ', '.join(METHODS))
    return methods


def _json(value):
    return value.tolist() if hasattr(value, 'tolist') else str(value)


def _align(points, target_palm, scale):
    import numpy as np
    palm = points[[0, 5, 17]]
    x, y = palm - palm.mean(0), target_palm - target_palm.mean(0)
    u, _, vt = np.linalg.svd(x.T @ y)
    rotation = vt.T @ np.diag([1., 1., np.linalg.det(vt.T @ u.T)]) @ u.T
    aligned = scale * (points - palm.mean(0)) @ rotation.T + target_palm.mean(0)
    return aligned - aligned[0] + target_palm[0]


def _tip_urdf(urdf, output, offsets):
    """Give dex the same mesh-tip proxies used by the mimic/MuJoCo model."""
    tree = ET.parse(urdf)
    root = tree.getroot()
    for mesh in root.findall('.//mesh'):
        filename = mesh.get('filename')
        if filename.startswith('package://gaiahand20_right/'):
            filename = filename[len('package://gaiahand20_right/'):]
        mesh.set('filename', str((urdf.parent / filename).resolve()))
    for finger in FINGERS:
        link = f'right_{finger}_comparison_tip'
        ET.SubElement(root, 'link', name=link)
        joint = ET.SubElement(root, 'joint', name=link + '_joint', type='fixed')
        ET.SubElement(joint, 'parent', link=f'right_{finger}_link_4')
        ET.SubElement(joint, 'child', link=link)
        ET.SubElement(joint, 'origin', xyz=' '.join(map(str, offsets[finger])), rpy='0 0 0')
    ET.indent(tree)
    tree.write(output, encoding='utf-8', xml_declaration=True)


def prepare_comparison(recording, output, methods=METHODS, fps=20., scale=None, max_frames=None, smooth=1.):
    import numpy as np
    import mujoco
    from modules.common.paths import HAND_URDF_DIR
    from modules.retargeting.fzmotion_gaia import sample_indices
    from modules.retargeting.fzmotion_hand import sha256, POINT_IDS
    from modules.retargeting.mimic_model import build_gaia_mjcf
    methods = validate_methods(methods)
    output = Path(output).expanduser().resolve()
    if output.is_relative_to(recording['session']):
        raise ValueError('输出不能放在原始采集会话中')
    if output.exists():
        raise ValueError(f'输出目录已存在，请使用 --replay 或新的 --output：{output}')
    if not np.isfinite(smooth) or not 0 < smooth <= 1:
        raise ValueError('smooth 必须在 (0,1] 内')
    if scale is not None and (not np.isfinite(scale) or not .1 <= scale <= 10):
        raise ValueError('固定 scale 必须在 0.1 到 10 之间')
    indices = sample_indices(recording['times'], fps)
    if max_frames is not None:
        if max_frames < 1:
            raise ValueError('max_frames 必须为正数')
        indices = indices[:max_frames]
    valid = recording['valid'][indices]
    if not valid.any():
        raise ValueError('没有可用于比较的有效右手观测')
    output.mkdir(parents=True)
    urdf = HAND_URDF_DIR / 'gaia_hand/gaiahand20_right.urdf'
    model_path = build_gaia_mjcf(urdf, output / 'model')
    model = mujoco.MjModel.from_xml_path(str(model_path))
    native = mujoco.MjData(model)
    names = [model.joint(i).name for i in range(model.njnt)]
    control_names = [model.actuator(i).name for i in range(model.nu)]
    limits = np.array(model.jnt_range)
    neutral = np.clip([.15 if n.endswith(('_2', '_3', '_4')) else 0. for n in names], limits[:, 0], limits[:, 1])
    native.qpos[:] = neutral
    mujoco.mj_forward(model, native)
    palm = np.stack([native.body(n).xpos.copy() for n in
                     ('right_base_link', 'right_index_link_1', 'right_little_link_1')])
    first = int(indices[np.flatnonzero(valid)[0]])
    source_palm = recording['points'][first, [0, 5, 17]]
    ratios = [np.linalg.norm(palm[a] - palm[b]) / np.linalg.norm(source_palm[a] - source_palm[b])
              for a, b in ((0, 1), (0, 2), (1, 2))]
    scale = float(np.median(ratios) if scale is None else scale)
    if not .1 <= scale <= 10:
        raise ValueError('自动尺度异常，请检查单位/手掌定义或指定 --scale')
    targets = np.full((len(indices), 21, 3), np.nan)
    for n in np.flatnonzero(valid):
        targets[n] = _align(recording['points'][indices[n]], palm, scale)
    offsets = {finger: model.site(f'right_{finger}_tip').pos.tolist() for finger in FINGERS}
    _tip_urdf(urdf, output / 'model/gaia_comparison.urdf', offsets)
    source_tree = ET.parse(urdf).getroot()
    joint_map = np.zeros((20, 16))
    for row, name in enumerate(names):
        if name in control_names:
            joint_map[row, control_names.index(name)] = 1.
        else:
            mimic = source_tree.find(f"joint[@name='{name}']/mimic")
            joint_map[row, control_names.index(mimic.get('joint'))] = float(mimic.get('multiplier', '1'))
    resets = []
    previous = -1
    for idx in indices:
        resets.append(not recording['valid'][previous + 1:idx].all())
        previous = int(idx)
    np.savez_compressed(output / 'input.npz', times=recording['times'][indices],
                        frame_numbers=recording['frame_numbers'][indices], source_indices=indices,
                        human_points=recording['points'][indices], targets=targets,
                        observation_valid=valid, statuses=recording['statuses'][indices], reset_before=resets)
    manifest = dict(schema_version=1, state='prepared', methods=methods, labels=LABELS,
                    session=str(recording['session']), source=str(recording['source']),
                    source_sha256=recording['source_sha256'], handedness='right',
                    unit=recording['unit'], unit_source=recording['unit_source'],
                    units=dict(position='m', angle='rad', time='s'),
                    sample_fps=fps, source_frames=len(recording['times']), frames=len(indices),
                    skeleton_name=recording['skeleton_name'], point_node_ids=list(POINT_IDS),
                    sampled_quality=[recording['quality'][i] for i in indices],
                    scale=scale, scale_mode='fixed for every method', palm_distance_ratios=ratios,
                    calibration_source_index=first, smooth=smooth, joint_names=names,
                    control_names=control_names, joint_limits_rad=limits, joint_map=joint_map,
                    neutral_qpos=neutral, tip_offsets_m=offsets, urdf=str(urdf),
                    urdf_sha256=sha256(urdf), model_sha256=sha256(model_path),
                    comparison_note='Same times/observations/scale/palm frame/distal mesh proxies; dex extra scaling and low-pass disabled.',
                    limitation='Geometry diagnostics, not measured contact accuracy; joint-angle axes/zero mapping remain a baseline.',
                    timestamp_meaning='host monotonic receipt relative to first source frame')
    (output / 'manifest.json').write_text(json.dumps(manifest, default=_json, ensure_ascii=False, indent=2) + '\n')
    return manifest


def evaluate_method(output, method):
    import numpy as np
    import mujoco
    output = Path(output)
    manifest = json.loads((output / 'manifest.json').read_text())
    with np.load(output / 'input.npz', allow_pickle=False) as z:
        targets = z['targets'].copy()
    path = output / method / 'trajectory.npz'
    with np.load(path, allow_pickle=False) as z:
        result = {key: z[key] for key in z.files}
    model = mujoco.MjModel.from_xml_path(str(output / 'model/right_hand.xml'))
    native = mujoco.MjData(model)
    tip_ids = [model.site(f'right_{finger}_tip').id for finger in FINGERS]
    dp_ids = [model.body(f'right_{finger}_link_4').id for finger in FINGERS]
    tips_idx, dp_idx = [4, 8, 12, 16, 20], [3, 7, 11, 15, 19]
    count = len(result['valid'])
    errors = np.full((count, 5), np.nan)
    directions = np.full((count, 5), np.nan)
    pinch = np.full((count, 4), np.nan)
    for i in np.flatnonzero(result['valid']):
        native.qpos[:] = result['angles'][i]
        mujoco.mj_forward(model, native)
        tips = native.site_xpos[tip_ids]
        target_tips = targets[i, tips_idx]
        errors[i] = np.linalg.norm(tips - target_tips, axis=1)
        distal = tips - native.xpos[dp_ids]
        target_distal = target_tips - targets[i, dp_idx]
        cosines = np.sum(distal * target_distal, axis=1) / (
            np.linalg.norm(distal, axis=1) * np.linalg.norm(target_distal, axis=1))
        directions[i] = np.degrees(np.arccos(np.clip(cosines, -1, 1)))
        pinch[i] = np.abs(np.linalg.norm(tips[1:] - tips[:1], axis=1) -
                          np.linalg.norm(target_tips[1:] - target_tips[:1], axis=1))
    result.update(tip_error_m=errors, direction_error_deg=directions, pinch_distance_error_m=pinch)
    np.savez_compressed(path, **result)
    valid = result['valid']
    timings = result['solve_time_ms'][valid]
    return dict(method=method, valid_frames=int(valid.sum()), invalid_frames=int((~valid).sum()),
                mean_tip_error_mm=float(np.mean(errors[valid]) * 1000) if valid.any() else None,
                mean_direction_error_deg=float(np.mean(directions[valid])) if valid.any() else None,
                mean_pinch_distance_error_mm=float(np.mean(pinch[valid]) * 1000) if valid.any() else None,
                first_solve_ms=float(timings[0]) if len(timings) else None,
                subsequent_p50_ms=float(np.median(timings[1:])) if len(timings) > 1 else None)


def solve_comparison(output, dex_python=None):
    from modules.common.paths import ROOT, runtime_python
    output = Path(output).expanduser().resolve()
    manifest = json.loads((output / 'manifest.json').read_text())
    methods = validate_methods(manifest['methods'])
    summary = []
    for method in methods:
        interpreter = str(dex_python or runtime_python('retargeting')) if method in ('position', 'vector') else sys.executable
        if not Path(interpreter).is_file():
            raise FileNotFoundError(f'解释器不存在：{interpreter}')
        print(f'[{LABELS[method]}] 求解相同的 {manifest["frames"]} 帧', flush=True)
        env = dict(os.environ)
        env.setdefault('OMP_NUM_THREADS', '1')
        result = subprocess.run([interpreter, '-m', 'modules.retargeting.fzmotion_comparison_worker',
                                 '--output', str(output), '--method', method], cwd=ROOT, env=env)
        if result.returncode:
            raise RuntimeError(f'{method} 后端失败（退出码 {result.returncode}）；原始数据和已有方法结果保留。')
        summary.append(evaluate_method(output, method))
    import numpy as np
    bundles = []
    for method in methods:
        with np.load(output / method / 'trajectory.npz', allow_pickle=False) as z:
            bundles.append({key: z[key] for key in ('valid', 'tip_error_m', 'direction_error_deg', 'pinch_distance_error_m')})
    common_valid = np.logical_and.reduce([bundle['valid'] for bundle in bundles])
    for row, bundle in zip(summary, bundles):
        row['common_valid_frames'] = int(common_valid.sum())
        row['common_mean_tip_error_mm'] = float(np.mean(bundle['tip_error_m'][common_valid]) * 1000) if common_valid.any() else None
        row['common_mean_direction_error_deg'] = float(np.mean(bundle['direction_error_deg'][common_valid])) if common_valid.any() else None
        row['common_mean_pinch_distance_error_mm'] = float(np.mean(bundle['pinch_distance_error_m'][common_valid]) * 1000) if common_valid.any() else None
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    with (output / 'summary.csv').open('w', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    manifest['state'] = 'complete'
    (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session', type=Path, help='与 fzmotion_gaia_ako.py 相同的录制目录')
    parser.add_argument('--unit', choices=['mm', 'cm', 'm'])
    parser.add_argument('--hand-name', default='RightHandSys0')
    parser.add_argument('--skeleton-space', choices=['local', 'world'])
    parser.add_argument('--output', type=Path)
    parser.add_argument('--methods', nargs=7, choices=METHODS, default=METHODS, help='七种方法的排列顺序')
    parser.add_argument('--fps', type=float, default=20.)
    parser.add_argument('--scale', type=float)
    parser.add_argument('--smooth', type=float, default=1.)
    parser.add_argument('--max-frames', type=int)
    parser.add_argument('--dex-python', help='Position/Vector 的解释器，默认 config/runtime.json')
    parser.add_argument('--inspect', action='store_true')
    parser.add_argument('--replay', action='store_true', help='读取已生成比较结果，不重新计算')
    parser.add_argument('--show', action='store_true', help='打开共同时间轴的 2×4 实时回放窗口（较卡顿）')
    parser.add_argument('--no-render', action='store_true', help='仅计算并导出 PNG，跳过离线导出 MP4 视频')
    parser.add_argument('--mp4', type=Path, help='指定离线导出 MP4 的路径（默认保存在输出目录下的 comparison.mp4）')
    parser.add_argument('--dpi', type=int, default=100, help='离线渲染 MP4 的 DPI 分辨率（默认 100，设为 80 更快）')
    parser.add_argument('--time', type=float, default=0., help='首张 comparison.png 的时间秒数')
    parser.add_argument('--snapshot-times', nargs='*', type=float, help='额外导出这些时间的 2×4 PNG')
    args = parser.parse_args(argv)
    if not args.session and (not args.replay or not args.output):
        parser.error('拟合/检查需要 --session；--replay 需要 --output')
    from modules.common.paths import OUTPUT_ROOT
    output = (args.output or OUTPUT_ROOT / 'retargeting' / f'{args.session.name}_gaia_comparison').expanduser().resolve()
    try:
        if args.inspect:
            from modules.retargeting.fzmotion_gaia import inspect_session
            print(json.dumps(inspect_session(args.session), ensure_ascii=False, indent=2))
            return 0
        if not args.replay:
            from modules.retargeting.fzmotion_hand import load_hand_session
            recording = load_hand_session(args.session, args.unit, args.hand_name, args.skeleton_space)
            manifest = prepare_comparison(recording, output, args.methods, args.fps,
                                          args.scale, args.max_frames, args.smooth)
            print(f'共同尺度：{manifest["scale"]:.4f}；输出：{output}', flush=True)
            solve_comparison(output, args.dex_python)
        from modules.visualization.fzmotion_comparison import show_comparison
        mp4_path = None if args.no_render else (args.mp4 or output / 'comparison.mp4')
        show_comparison(output, preview=output / 'comparison.png', at=args.time,
                        snapshot_times=args.snapshot_times, interactive=args.show,
                        mp4=mp4_path, dpi=args.dpi)
        print(f'2×4 比较图：{output / "comparison.png"}', flush=True)
        if mp4_path is not None:
            print(f'2×4 离线视频：{Path(mp4_path).expanduser().resolve()}', flush=True)
        return 0
    except (ValueError, KeyError, OSError, RuntimeError, ImportError) as exc:
        print(f'无法完成七方法比较：{exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())