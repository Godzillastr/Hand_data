"""Read-only recording to offline Gaia trajectory pipeline."""
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from modules.retargeting.sparse_gaia import (
    FINGERS, SparseAKO, fit_similarity, hand_local_tips, load_session,
    points_for_mapping, validate_mapping,
)


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def calibrate(recording, mapping, model):
    validate_mapping(mapping)
    idx = mapping['calibration_frame']
    if idx >= len(recording['frames']):
        raise ValueError('标定帧超出会话范围')
    back, tips = points_for_mapping(recording['frames'][idx], mapping)
    local, _ = hand_local_tips(back, back, tips)
    calibration = fit_similarity(local, model.fk(model.neutral)[0])
    return back, calibration


def retarget_session(session, mapping, model, output, fps=20., progress=None):
    session, output = Path(session).resolve(), Path(output).resolve()
    if output.is_relative_to(session):
        raise ValueError('输出目录不能位于原始采集会话内')
    if not np.isfinite(fps) or not 1 <= fps <= 120:
        raise ValueError('输出 fps 必须在 1 到 120 之间')
    validate_mapping(mapping)
    recording = load_session(session)
    digest = file_sha256(recording['source'])
    if mapping.get('session_source_sha256') != digest:
        raise ValueError('映射文件与本会话不匹配，请用 --setup 重新标定并保存')
    back, calibration = calibrate(recording, mapping, model)
    rotation = np.asarray(calibration['rotation'])
    translation = np.asarray(calibration['translation'])
    # Select real received samples, never interpolate or fabricate missing markers.
    grid = np.arange(0., recording['times'][-1], 1./fps)
    indices = np.unique(np.r_[np.searchsorted(recording['times'], grid), len(recording['frames'])-1])
    count = len(indices)
    controls = np.full((count, len(model.control_names)), np.nan)
    angles = np.full((count, len(model.joint_names)), np.nan)
    targets = np.full((count, 5, 3), np.nan)
    valid = np.zeros(count, dtype=bool)
    errors, edge_errors = np.full(count, np.nan), np.full(count, np.nan)
    statuses = []
    solver = SparseAKO(model)
    for n, idx in enumerate(indices):
        try:
            cur_back, tips = points_for_mapping(recording['frames'][idx], mapping)
            local, edge_errors[n] = hand_local_tips(back, cur_back, tips)
            targets[n] = calibration['scale'] * local @ rotation.T + translation
            result = solver.solve(targets[n])
            valid[n], errors[n] = result['valid'], result['tip_error_m']
            statuses.append(result['status'])
            if valid[n]:
                controls[n] = result['controls']
                angles[n] = model.full_angles(controls[n])
        except ValueError as exc:
            statuses.append(str(exc))
        if progress is not None:
            progress(n+1, count)
    times, numbers = recording['times'][indices], recording['frame_numbers'][indices]
    manifest = dict(
        algorithm='AKO sparse observation adaptation / NumPy FK + SciPy SLSQP',
        orientation_objective=False, handedness='left', units=dict(position='m', angle='rad', time='s'),
        references=['https://arxiv.org/abs/2506.09384',
                    'https://github.com/mimicrobotics/mimic_retargeter_lab'],
        session=str(session), source_sha256=digest, mapping=mapping,
        urdf=str(model.urdf), urdf_sha256=file_sha256(model.urdf),
        calibration=calibration, calibration_robot_controls=model.neutral.tolist(),
        calibration_note='Selected human open pose to URDF zero/clipped neutral; frozen proper similarity.',
        tip_proxy_note='Centroid of distal mesh vertices within 2 mm of local +X maximum; not anatomical joint centers.',
        tip_offsets={f: model.tip_offsets[f].tolist() for f in FINGERS},
        joint_names=model.joint_names, control_names=model.control_names,
        joint_map=model.joint_map.tolist(), joint_bias=model.bias.tolist(),
        solver=solver.config, sample_fps=fps, timestamp_meaning='host monotonic receipt, relative to first mocap frame',
        frames=count, valid_frames=int(valid.sum()), invalid_frames=int((~valid).sum()),
        mean_tip_error_mm=float(np.nanmean(errors[valid])*1000) if valid.any() else None,
        max_tip_error_mm=float(np.nanmax(errors[valid])*1000) if valid.any() else None,
        invalid_policy='NaN angles, explicit status; viewer holds last valid pose only for continuity.',
        limitation='Only tip positions observed; human internal joint angles and tip orientations are not recovered.',
    )
    output.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(output/'trajectory.npz', times=times, frame_numbers=numbers,
                        source_indices=indices, controls=controls, angles=angles,
                        targets=targets, valid=valid, tip_error_m=errors,
                        edge_error_m=edge_errors, statuses=np.asarray(statuses))
    with (output/'gaia_left.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['time_s', 'source_frame', 'valid', 'mean_tip_error_mm', 'status'] + model.joint_names)
        for n in range(count):
            writer.writerow([times[n], numbers[n], int(valid[n]), errors[n]*1000, statuses[n]] + angles[n].tolist())
    (output/'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
    return dict(times=times, frame_numbers=numbers, controls=controls, angles=angles,
                targets=targets, valid=valid, manifest=manifest, statuses=np.asarray(statuses),
                tip_error_m=errors, output=output)
