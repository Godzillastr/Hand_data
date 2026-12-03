"""Callable Gaia adapters using unmodified upstream mimic algorithms.

Run in the optional Python 3.12 environment documented in
docs/gaia_mimic_workflow.md. Inputs are standard 21-point hands in meters,
wrist-local and already expressed in Gaia axes.
"""
from pathlib import Path
import sys
import time

import numpy as np
import yaml

from modules.common.paths import add_dependency
add_dependency('dex')

from modules.common.paths import HAND_URDF_DIR, MIMIC_ROOT, DEX_SOURCE_ROOT
from modules.common.paths import OUTPUT_ROOT as WORKSPACE_OUTPUT_ROOT
from modules.retargeting.mimic_model import build_gaia_mjcf, create_gaia_hand

UPSTREAM_REVISION = '4bf36ddc3516c3bdf651f857ce39db87673af585'
CONFIG_DIR = Path(__file__).with_name('configs') / 'mimic_gaia'
METHODS = ('joint_angle', 'hybrid', 'ako', 'keyvector', 'dexpilot')


def available_methods():
    return list(METHODS)


def load_upstream(upstream_path=None):
    path = Path(upstream_path or MIMIC_ROOT).expanduser().resolve()
    revision_file = path / 'UPSTREAM_REVISION'
    if not (path / 'mimic_retargeter_lab').is_dir() or not revision_file.is_file():
        raise RuntimeError('mimic dependency missing; install the pinned mimic dependency and configure its runtime')
    if revision_file.read_text().strip() != UPSTREAM_REVISION:
        raise RuntimeError(f'Expected mimic revision {UPSTREAM_REVISION}; use the setup script')
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
    return path


def _validate_points(points):
    points = np.asarray(points, dtype=np.float64)
    if points.shape != (21,3) or not np.isfinite(points).all():
        raise ValueError('Hand points must have finite shape (21, 3)')
    points = points - points[0]
    for start in (1,5,9,13,17):
        if np.any(np.linalg.norm(np.diff(points[start:start+4],axis=0),axis=1) < 1e-8):
            raise ValueError('Degenerate hand: zero-length finger segment')
    if np.linalg.norm(np.cross(points[5], points[17])) < 1e-10:
        raise ValueError('Degenerate palm landmarks')
    if np.max(np.linalg.norm(points,axis=1)) > 2:
        raise ValueError('Input must be in meters, not millimeters')
    return points.astype(np.float32)


class _ObservedSolver:
    """Observe upstream optimizer status without changing its result or loss."""
    def __init__(self, solver):
        self.solver = solver
        self.last_result = None

    def run(self, *args, **kwargs):
        self.last_result = self.solver.run(*args, **kwargs)
        return self.last_result


class MimicGaiaRetargeter:
    def __init__(self, method, model_dir=None, smooth=0.15, scale=1.4,
                 upstream_path=None, strict=False):
        if method not in METHODS:
            raise ValueError(f'Unsupported method {method!r}; choose {METHODS}')
        if not np.isfinite(smooth) or not 0 < smooth <= 1:
            raise ValueError('smooth must be in (0, 1]')
        if not np.isfinite(scale) or scale <= 0:
            raise ValueError('scale must be finite and positive')
        load_upstream(upstream_path)
        from mimic_retargeter_lab.hand_models import ManoKeypointHandModel
        from mimic_retargeter_lab.retargeting.online import create_retargeter as upstream_factory
        from mimic_retargeter_lab.types import Chirality, Retargeter, HandLandmark
        model_dir = Path(model_dir or WORKSPACE_OUTPUT_ROOT / 'retargeting/mimic_gaia/model')
        build_gaia_mjcf(HAND_URDF_DIR / 'gaia_hand/gaiahand20_right.urdf', model_dir)
        self.hand = create_gaia_hand(model_dir)
        self.joint_names = self.hand.get_qpos_joint_names()
        self.actuated_joint_names = self.hand.get_actuated_joint_names()
        all_limits = self.hand.get_joint_limits()
        self.joint_limits = np.array([all_limits[n] for n in self.joint_names])
        ctrl_limits = self.hand.get_actuated_joint_limits()
        self._ctrl_limits = np.array([ctrl_limits[n] for n in self.actuated_joint_names])
        config = yaml.safe_load((CONFIG_DIR / f'{method}.yaml').read_text())['config']
        geometric = config['keyvector'] if method == 'hybrid' else config
        if method != 'joint_angle':
            geometric['precomputed_scale'] = float(scale)
        # Save a plain YAML-compatible snapshot before converting semantic enums.
        self.config = yaml.safe_load(yaml.safe_dump(config))
        if method != 'joint_angle':
            geometric['alignment_landmarks'] = [HandLandmark(n) for n in geometric['alignment_landmarks']]
        self.backend = upstream_factory(Retargeter(method),
                                       from_model=ManoKeypointHandModel(chirality=Chirality.RIGHT),
                                       to_model=self.hand, **config)
        self._observer = None
        if method != 'joint_angle':
            optimizer = self.backend._keyvector if method == 'hybrid' else self.backend
            self._observer = _ObservedSolver(optimizer._solver)
            optimizer._solver = self._observer
        self.method, self.smooth, self.scale, self.strict = method, float(smooth), float(scale), strict
        self.reset()

    def reset(self):
        self.backend.reset()
        self._filtered = None
        self.last_info = {}

    def __call__(self, points):
        points = _validate_points(points)
        start = time.perf_counter()
        controls, _ = self.backend.retarget(points)
        controls = np.asarray(controls, dtype=np.float64).reshape(-1)
        elapsed = (time.perf_counter() - start) * 1000
        if controls.shape != (16,) or not np.isfinite(controls).all():
            raise RuntimeError(f'{self.method} returned invalid Gaia controls')
        success, status = True, 0
        if self._observer is not None:
            state = self._observer.last_result.state
            success = bool(state.success)
            status = int(state.status)
        self.last_info = dict(solve_time_ms=elapsed, solver_success=success, solver_status=status,
                              clipped_controls=int(np.count_nonzero((controls < self._ctrl_limits[:,0]) |
                                                                   (controls > self._ctrl_limits[:,1]))))
        if self.strict and not success:
            raise RuntimeError(f'{self.method} SLSQP failed (status {status})')
        controls = np.clip(controls, self._ctrl_limits[:,0], self._ctrl_limits[:,1])
        if self._filtered is not None:
            controls = self._filtered + self.smooth * (controls - self._filtered)
        self._filtered = controls.copy()
        qpos = self.hand.joint_map @ controls
        if np.any(qpos < self.joint_limits[:,0] - 1e-7) or np.any(qpos > self.joint_limits[:,1] + 1e-7):
            raise RuntimeError('Gaia coupling map produced an out-of-range joint')
        return qpos


def create_retargeter(method='joint_angle', **kwargs):
    """Return an independent callable with reset(), joint_names and last_info."""
    return MimicGaiaRetargeter(method, **kwargs)


def retarget_sequence(points, method='joint_angle', fps=30, **kwargs):
    """Retarget (N,21,3) into the repository's full-joint trajectory format."""
    points = np.asarray(points)
    if points.ndim != 3 or points.shape[1:] != (21,3) or not len(points):
        raise ValueError('Sequence must have nonempty shape (N, 21, 3)')
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError('fps must be finite and positive')
    # Validate before any optimizer state advances.
    for frame in points:
        _validate_points(frame)
    retarget = create_retargeter(method, **kwargs)
    qpos, info = [], []
    for frame in points:
        qpos.append(retarget(frame))
        info.append(retarget.last_info.copy())
    meta = dict(
        config_path=str(DEX_SOURCE_ROOT / 'src/dex_retargeting/configs/offline/gaia_hand_right.yml'),
        joint_names=retarget.joint_names, dof=20, fps=float(fps),
        frame_indices=np.arange(len(points)), source_frame_count=len(points),
        retargeting_type=f'MIMIC_{method.upper()}', retargeting_label=f'mimic {method}',
        hand_type='right', wrist_fixed=True, smoothing_alpha=retarget.smooth,
        upstream_repository='https://github.com/mimicrobotics/mimic_retargeter_lab',
        upstream_revision=UPSTREAM_REVISION, method_config=retarget.config,
        scale=retarget.scale, scale_mode=('not used by joint-angle mapping' if method == 'joint_angle'
                                         else 'fixed; upstream palm Kabsch alignment'),
        landmark_definition='distal mesh tip proxies; contact offsets uncalibrated',
        tip_offsets_m=retarget.hand.tip_offsets,
        coordinate_system='wrist-local, Gaia axes, meters',
        timing_includes_first_call_compilation=True,
    )
    for key in ('solve_time_ms','solver_success','solver_status','clipped_controls'):
        meta[key] = [row[key] for row in info]
    return dict(human_data=points.copy(), data=np.array(qpos), meta_data=meta)
