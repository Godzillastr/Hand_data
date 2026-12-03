"""Continuous MANO right-hand data and Gaia Position retargeting, without graphics."""

import json
from pathlib import Path

import numpy as np

from modules.common.paths import add_dependency
add_dependency('dex')

from modules.mano.gaia_demo import mano_keypoints


def validate_motion(motion):
    result = dict(motion)
    poses = np.asarray(result['poses'], dtype=np.float32)
    if poses.ndim != 2 or poses.shape[1:] != (48,) or not len(poses):
        raise ValueError('poses must have nonempty shape (N, 48)')
    if not np.isfinite(poses).all():
        raise ValueError('poses must be finite')
    count = len(poses)
    betas = np.asarray(result.get('betas', np.zeros(10)), dtype=np.float32)
    if betas.shape == (10,):
        betas = np.broadcast_to(betas, (count, 10)).copy()
    if betas.shape != (count, 10) or not np.isfinite(betas).all():
        raise ValueError('betas must have finite shape (10,) or (N, 10)')
    fps = float(result.get('fps', 30))
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError('fps must be finite and positive')
    flat = result.get('flat_hand_mean', False)
    if np.asarray(flat).shape != () or np.asarray(flat).dtype.kind != 'b':
        raise ValueError('flat_hand_mean must be a scalar boolean')
    frames = np.asarray(result.get('frame_indices', np.arange(count)))
    if (frames.shape != (count,) or frames.dtype.kind not in 'iu'
            or np.any(frames < 0) or np.any(np.diff(frames.astype(np.int64)) != 1)):
        raise ValueError('frame_indices must be contiguous increasing nonnegative integers')
    result.update(poses=poses, betas=betas, fps=fps, flat_hand_mean=bool(flat),
                  frame_indices=frames.astype(np.int64))
    return result


def save_motion(path, motion):
    motion = validate_motion(motion)
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, **motion)


def load_motion(path):
    with np.load(Path(path).expanduser(), allow_pickle=False) as data:
        motion = {name: data[name] for name in data.files}
    return validate_motion(motion)


def load_interhand(annotation_path, data_path, capture_id=None, sequence_name=None,
                   start_frame=None, max_frames=180, fps=30):
    """Select a single contiguous right-hand run, grouped by recording metadata.

    InterHand pose values are axis-angle offsets from the model hand mean.
    ``data_path`` may be either the official *_data.json or *_joint_3d.json.
    """
    if max_frames <= 0:
        raise ValueError('max_frames must be positive')
    annotation_path, data_path = Path(annotation_path), Path(data_path)
    annotations = json.loads(annotation_path.read_text())
    metadata = json.loads(data_path.read_text())
    groups = {}
    if 'images' in metadata:
        for image in metadata['images']:
            key = str(image['capture']), image['seq_name']
            groups.setdefault(key, set()).add(int(image['frame_idx']))
    else:
        for capture, frames in metadata.items():
            for frame, item in frames.items():
                groups.setdefault((str(capture), item['seq']), set()).add(int(frame))
    runs = []
    for (capture, name), frames in sorted(groups.items()):
        if capture_id is not None and capture != str(capture_id):
            continue
        if sequence_name is not None and name != sequence_name:
            continue
        current = []
        for frame in sorted(frames):
            fit = annotations.get(capture, {}).get(str(frame), {}).get('right')
            if fit is None or (start_frame is not None and frame < start_frame):
                if current:
                    runs.append((capture, name, current))
                    current = []
                continue
            if current and frame != current[-1][0] + 1:
                runs.append((capture, name, current))
                current = []
            current.append((frame, fit))
        if current:
            runs.append((capture, name, current))
    if start_frame is not None:
        runs = [run for run in runs if run[2][0][0] == start_frame]
    if not runs:
        raise ValueError('No contiguous right-hand frames available for this selection')
    capture, name, frames = max(runs, key=lambda item: len(item[2]))
    frames = frames[:max_frames]
    return validate_motion(dict(
        poses=np.array([fit['pose'] for _, fit in frames]),
        betas=np.array([fit['shape'] for _, fit in frames]),
        frame_indices=np.array([frame for frame, _ in frames]),
        fps=fps, flat_hand_mean=False, capture_id=capture, sequence_name=name,
        source_annotation=str(annotation_path.resolve()),
        source_metadata=str(data_path.resolve()),
        source_dataset='InterHand2.6M',
    ))


def generate_mano_geometry(model_path, motion):
    """Generate meshes and 21 points once for reuse by different retargeters."""
    motion = validate_motion(motion)
    model_path = Path(model_path).expanduser().resolve()
    if not model_path.is_file():
        raise FileNotFoundError(f'MANO model not found: {model_path}')
    if 'LEFT' in model_path.stem.upper():
        raise ValueError('A RIGHT MANO model is required')
    if model_path.suffix.lower() not in ('.npz', '.pkl'):
        raise ValueError('MANO model must be .npz or .pkl')
    try:
        import smplx
        import torch
    except ImportError as exc:
        raise RuntimeError('Install the optional backend: python -m pip install smplx==0.1.28 torch') from exc
    try:
        model = smplx.MANO(str(model_path), ext=model_path.suffix.lower()[1:],
                           use_pca=False, flat_hand_mean=motion['flat_hand_mean'],
                           is_rhand=True)
    except (ImportError, AttributeError) as exc:
        raise RuntimeError('Use a cleaned MANO_RIGHT.npz; see docs/mano_gaia_workflow.md') from exc
    vertices, points = [], []
    rotation = np.array([[0, -1, 0], [0, 0, 1], [-1, 0, 0]])
    # Global orientation and translation are discarded in fixed-wrist mode.
    with torch.no_grad():
        for start in range(0, len(motion['poses']), 64):
            poses = torch.from_numpy(motion['poses'][start:start + 64].copy())
            betas = torch.from_numpy(motion['betas'][start:start + 64].copy())
            zero_root = torch.zeros((len(poses), 3))
            output = model(hand_pose=poses[:, 3:], betas=betas,
                           global_orient=zero_root, transl=zero_root)
            for mesh, joints in zip(output.vertices.numpy(), output.joints.numpy()):
                points.append(mano_keypoints(joints, mesh) @ rotation.T)
                vertices.append((mesh - joints[0]) @ rotation.T)
    return dict(vertices=np.array(vertices), faces=model.faces.copy()), np.array(points)


def retarget_motion(*args, **kwargs):
    """Compatibility call into the canonical retargeting implementation."""
    from modules.retargeting.position import retarget_motion as implementation
    return implementation(*args, **kwargs)
