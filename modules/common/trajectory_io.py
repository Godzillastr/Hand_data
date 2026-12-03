"""Trajectory format shared by offline detection, retargeting and rendering.

Human samples use wrist-local MANO-oriented coordinates in meters. Samples are
stored only for detected frames; metadata retains their source video timing.
"""

# Keep direct-file execution independent of the current working directory.
if __package__ in (None, ""):
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))

from modules.common.paths import add_dependency
add_dependency('dex')

from modules.common.paths import resolve_resource_path


import pickle
from pathlib import Path

import numpy as np


class NumpyCompatUnpickler(pickle.Unpickler):
    """Read NumPy 2 pickles in environments still using NumPy 1."""

    def find_class(self, module, name):
        if np.lib.NumpyVersion(np.__version__) < "2.0.0" and module.startswith(
            "numpy._core"
        ):
            module = module.replace("numpy._core", "numpy.core", 1)
        return super().find_class(module, name)


def trajectory_fps(meta_data):
    """Legacy files without frame rate information use 30 FPS."""
    fps = float(meta_data.get("fps", 30.0))
    if not np.isfinite(fps) or fps <= 0:
        raise ValueError("Trajectory fps must be finite and positive")
    return fps


def _timing(meta_data, sample_count):
    indices = np.asarray(meta_data.get("frame_indices", np.arange(sample_count)))
    if (
        indices.shape != (sample_count,)
        or indices.dtype.kind not in "iu"
        or np.any(indices < 0)
        or np.any(np.diff(indices.astype(np.int64)) <= 0)
    ):
        raise ValueError(
            "frame_indices must be increasing nonnegative integer source frame numbers"
        )
    count = meta_data.get("source_frame_count", int(indices[-1]) + 1)
    if not isinstance(count, (int, np.integer)) or count <= indices[-1]:
        raise ValueError("frame_indices must be smaller than source_frame_count")
    return indices.astype(np.int64), int(count)


def normalize_trajectory(payload, require_human=False, require_robot=False):
    """Normalize old arrays/dictionaries and reject inconsistent trajectories."""
    result = dict(payload) if isinstance(payload, dict) else {"human_data": payload}
    meta_data = dict(result.get("meta_data", {}))
    # Saved trajectories retain old absolute config paths. Resolve the in-memory
    # metadata at the reader boundary; never rewrite the original recording.
    if meta_data.get("config_path") is not None:
        meta_data["config_path"] = str(resolve_resource_path(meta_data["config_path"]))
    human = result.get("human_data")
    if human is None:
        human = result.get("human_joint")
    robot = result.get("data")
    if require_human and human is None:
        raise ValueError("Trajectory requires human_data (or legacy human_joint)")
    if require_robot and robot is None:
        raise ValueError(
            "Trajectory requires robot data; run retarget_from_pickle.py first"
        )
    sample_count = None
    if human is not None:
        human = np.asarray(human, dtype=float)
        if (
            human.ndim != 3
            or human.shape[1:] != (21, 3)
            or len(human) == 0
            or not np.all(np.isfinite(human))
        ):
            raise ValueError("human_data must have finite, nonempty shape (N, 21, 3)")
        result["human_data"] = human
        result["human_joint"] = human  # Transitional alias for older consumers.
        sample_count = len(human)
    if robot is not None:
        robot = np.asarray(robot, dtype=float)
        if robot.ndim != 2 or 0 in robot.shape or not np.all(np.isfinite(robot)):
            raise ValueError("Robot data must have finite, nonempty shape (N, dof)")
        if sample_count is not None and len(robot) != sample_count:
            raise ValueError(
                "Robot data and human_data must contain the same number of samples"
            )
        if (
            "joint_names" in meta_data
            and len(meta_data["joint_names"]) != robot.shape[1]
        ):
            raise ValueError("joint_names length must match robot data dof")
        if "dof" in meta_data and meta_data["dof"] != robot.shape[1]:
            raise ValueError("Metadata dof must match robot data")
        result["data"] = robot
        sample_count = len(robot)
    if sample_count is None:
        raise ValueError("Trajectory contains neither human nor robot samples")
    indices, count = _timing(meta_data, sample_count)
    meta_data.update(
        fps=trajectory_fps(meta_data), frame_indices=indices, source_frame_count=count
    )
    result["meta_data"] = meta_data
    return result


def load_trajectory(path, require_human=False, require_robot=False):
    """Load a trusted local pickle and expose one consistent dictionary format."""
    with resolve_resource_path(path).open("rb") as stream:
        payload = NumpyCompatUnpickler(stream).load()
    return normalize_trajectory(payload, require_human, require_robot)


def validate_output_path(input_path, output_path, meta_data=None):
    """Protect the input pickle and its recorded source video from overwrite."""
    if output_path is None:
        return
    output = Path(output_path).expanduser().resolve()
    if output == resolve_resource_path(input_path).resolve():
        raise ValueError("Output path cannot overwrite the input trajectory")
    source = (meta_data or {}).get("source_video")
    if source is not None and output == resolve_resource_path(source).resolve():
        raise ValueError("Output path cannot overwrite the recorded source video")


def save_trajectory(path, human_data, meta_data, data=None):
    """Validate before writing, respecting the caller's complete output path."""
    payload = {"meta_data": dict(meta_data, schema_version=1)}
    if human_data is not None:
        payload["human_data"] = human_data
    if data is not None:
        payload["data"] = data
    payload = normalize_trajectory(payload)
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as stream:
        pickle.dump(payload, stream, protocol=pickle.HIGHEST_PROTOCOL)
    return payload


def playback_indices(meta_data, sample_count):
    """Hold the latest detected pose through missing frames on the source timeline.

    Before the first detection, use the first available pose. Legacy recordings
    without timing metadata play each sample exactly once.
    """
    if sample_count <= 0:
        raise ValueError("Cannot play an empty trajectory")
    indices, count = _timing(meta_data, sample_count)
    return np.maximum(np.searchsorted(indices, np.arange(count), side="right") - 1, 0)
