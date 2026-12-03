"""One real retargeter per process, in its configured dependency environment."""
import argparse
import json
from pathlib import Path
import time

import numpy as np

from modules.retargeting.fzmotion_comparison import METHODS, _json


def _dex_solver(method, output, manifest):
    from modules.common.paths import add_dependency, DEX_SOURCE_ROOT
    add_dependency('dex')
    from dex_retargeting.retargeting_config import RetargetingConfig
    directory = DEX_SOURCE_ROOT / 'src/dex_retargeting/configs'
    config = directory / ('offline/gaia_hand_right.yml' if method == 'position' else 'teleop/gaia_hand_right.yml')
    tips = [f'right_{finger}_comparison_tip' for finger in ('thumb', 'index', 'middle', 'ring', 'little')]
    override = dict(urdf_path=str(output / 'model/gaia_comparison.urdf'),
                    scaling_factor=1., low_pass_alpha=-1.)
    override['target_link_names' if method == 'position' else 'target_task_link_names'] = tips
    configured = RetargetingConfig.load_from_file(config, override=override)
    solver = configured.build()
    names = list(solver.optimizer.robot.dof_joint_names)
    neutral = np.array(manifest['neutral_qpos'])[[manifest['joint_names'].index(n) for n in names]]

    def reset():
        solver.reset()
        solver.set_qpos(neutral)
    reset()
    return solver, names, reset, dict(source_config=str(config), overrides=override)


def run_method(output, method):
    output = Path(output).expanduser().resolve()
    if method not in METHODS:
        raise ValueError(f'不支持的方法：{method}')
    manifest = json.loads((output / 'manifest.json').read_text())
    if method not in manifest['methods']:
        raise ValueError('方法不在本次比较列表中')
    with np.load(output / 'input.npz', allow_pickle=False) as z:
        source = {key: z[key] for key in z.files}
    destination = output / method
    destination.mkdir(exist_ok=False)
    is_dex = method in ('position', 'vector')
    if is_dex:
        solver, names, reset, configuration = _dex_solver(method, output, manifest)
    else:
        from modules.retargeting.mimic_backend import create_retargeter
        solver = create_retargeter(method, model_dir=destination / 'model', scale=manifest['scale'], smooth=1.)
        names, reset, configuration = solver.joint_names, solver.reset, solver.config
    canonical = manifest['joint_names']
    control_names = manifest['control_names']
    active_columns = [names.index(n) for n in control_names]
    limits = np.array(manifest['joint_limits_rad'])
    control_limits = limits[[canonical.index(n) for n in control_names]]
    joint_map = np.array(manifest['joint_map'])
    count = len(source['times'])
    angles = np.full((count, 20), np.nan)
    controls = np.full((count, 16), np.nan)
    valid = np.zeros(count, dtype=bool)
    durations = np.full(count, np.nan)
    codes = np.full(count, -999, dtype=int)
    clipped = np.zeros(count, dtype=int)
    statuses, previous = [], None
    for i in range(count):
        if not source['observation_valid'][i]:
            statuses.append('invalid_observation: ' + str(source['statuses'][i]))
            reset()
            previous = None
            continue
        if source['reset_before'][i]:
            reset()
            previous = None
        try:
            start = time.perf_counter()
            if is_dex:
                indices = solver.optimizer.target_link_human_indices
                points = source['targets'][i]
                reference = points[indices] if method == 'position' else points[indices[1]] - points[indices[0]]
                qpos = solver.retarget(reference)
                codes[i] = solver.optimizer.opt.last_optimize_result()
                success = codes[i] > 0
            else:
                qpos = solver(source['human_points'][i])
                codes[i] = solver.last_info['solver_status']
                success = solver.last_info['solver_success']
            durations[i] = (time.perf_counter() - start) * 1000
            if not success:
                raise RuntimeError(f'optimizer status {codes[i]}')
            qpos = np.asarray(qpos)
            if qpos.shape != (20,) or not np.isfinite(qpos).all():
                raise ValueError('求解器返回了无效关节角')
            raw = qpos[active_columns]
            control = np.clip(raw, control_limits[:, 0], control_limits[:, 1])
            clipped[i] = np.count_nonzero(np.abs(raw - control) > 1e-7)
            if previous is not None:
                control = previous + manifest['smooth'] * (control - previous)
            qpos = joint_map @ control
            if np.any(qpos < limits[:, 0] - 1e-7) or np.any(qpos > limits[:, 1] + 1e-7):
                raise ValueError('耦合后的关节角超限')
            previous = control.copy()
            angles[i], controls[i], valid[i] = qpos, control, True
            statuses.append('ok')
        except (ValueError, RuntimeError) as exc:
            statuses.append('solver_failed: ' + str(exc))
            reset()
            previous = None
    np.savez_compressed(destination / 'trajectory.npz', times=source['times'],
                        frame_numbers=source['frame_numbers'], source_indices=source['source_indices'],
                        angles=angles, controls=controls, valid=valid, statuses=np.asarray(statuses),
                        solve_time_ms=durations, solver_status=codes, clipped_controls=clipped)
    (destination / 'method.json').write_text(json.dumps(
        dict(method=method, backend='dex-retargeting' if is_dex else 'mimic_retargeter_lab',
             config=configuration, valid_frames=int(valid.sum()), frames=count,
             clip_note='Common true URDF active bounds enforced after solve; common coupling map applied.',
             solver_status_note='dex: positive NLopt termination codes; mimic: SLSQP success or analytic mapping'),
        default=_json, ensure_ascii=False, indent=2) + '\n')
    print(f'[{method}] 有效 {int(valid.sum())}/{count}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--method', choices=METHODS, required=True)
    arguments = parser.parse_args()
    run_method(arguments.output, arguments.method)
