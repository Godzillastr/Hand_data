"""Sequential Gaia Position retargeting of validated MANO motion."""
from pathlib import Path
import numpy as np
from modules.common.paths import add_dependency
add_dependency('dex')
from modules.common.paths import HAND_URDF_DIR
from modules.mano.motion import validate_motion, generate_mano_geometry

def retarget_motion(model_path, motion, scale=1.4, smooth=0.15):
    """Generate MANO meshes and a sequential fixed-wrist Gaia joint trajectory."""
    motion = validate_motion(motion)
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError('scale must be finite and positive')
    if not np.isfinite(smooth) or not 0 < smooth <= 1:
        raise ValueError('smooth must be in (0, 1]')
    from dex_retargeting.constants import (
        HandType, RetargetingType, RobotName, get_default_config_path,
    )
    from dex_retargeting.optimizer_utils import LPFilter
    from dex_retargeting.retargeting_config import RetargetingConfig
    geometry, points = generate_mano_geometry(model_path, motion)
    model_path = Path(model_path).expanduser().resolve()
    config_path = get_default_config_path(RobotName.gaia, RetargetingType.position, HandType.right)
    RetargetingConfig.set_default_urdf_dir(str(HAND_URDF_DIR))
    solver = RetargetingConfig.load_from_file(config_path).build()
    solver.filter = LPFilter(smooth)
    indices = solver.optimizer.target_link_human_indices
    limits = solver.optimizer.robot.joint_limits
    qpos = np.array([
        np.clip(solver.retarget(joints[indices] * scale), limits[:, 0], limits[:, 1])
        for joints in points
    ])
    if not np.isfinite(qpos).all():
        raise RuntimeError('Gaia retargeting returned non-finite joint angles')
    count = len(qpos)
    trajectory = dict(human_data=np.array(points), data=qpos, meta_data=dict(
        config_path=str(config_path), joint_names=list(solver.joint_names), dof=qpos.shape[1],
        fps=motion['fps'], frame_indices=np.arange(count), source_frame_count=count,
        original_frame_indices=motion['frame_indices'].copy(),
        source_dataset=str(motion.get('source_dataset', 'MANO NPZ')),
        sequence_name=str(motion.get('sequence_name', 'MANO motion')),
        capture_id=str(motion.get('capture_id', '')),
        hand_type='right', retargeting_type='POSITION', position_scale=scale,
        smoothing_alpha=smooth, mano_model_path=str(model_path),
        flat_hand_mean=motion['flat_hand_mean'], wrist_fixed=True,
        coordinate_system='wrist-local, Gaia axes (-MANO_y, MANO_z, -MANO_x), meters',
    ))
    return geometry, trajectory
