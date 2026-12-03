"""Retarget recorded MANO right-hand motion and export a synchronized MP4."""

if __package__ in (None, ''):
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))

import argparse
from pathlib import Path
import sys

from modules.common.paths import add_dependency
add_dependency('dex')

from modules.common.paths import MANO_MODEL_PATH, MANO_SAMPLE_PATH
from modules.common.paths import OUTPUT_ROOT as WORKSPACE_OUTPUT_ROOT
RETARGET_OUTPUT_ROOT = WORKSPACE_OUTPUT_ROOT / "retargeting"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-path', type=Path,
                        default=MANO_SAMPLE_PATH)
    parser.add_argument('--mano-model-path', type=Path,
                        default=MANO_MODEL_PATH)
    parser.add_argument('--interhand-data-path', type=Path,
                        help='Official *_data.json or *_joint_3d.json for sequence boundaries.')
    parser.add_argument('--capture-id')
    parser.add_argument('--sequence-name')
    parser.add_argument('--start-frame', type=int)
    parser.add_argument('--max-frames', type=int, default=180)
    parser.add_argument('--fps', type=float, help='Source FPS override; InterHand default is 30.')
    parser.add_argument('--scale', type=float, default=1.4)
    parser.add_argument('--smooth', type=float, default=0.15)
    parser.add_argument('--output-path', type=Path,
                        default=RETARGET_OUTPUT_ROOT / 'mano_demo/gaia_motion.pkl')
    parser.add_argument('--output-video-path', type=Path,
                        default=RETARGET_OUTPUT_ROOT / 'mano_demo/mano_gaia_motion.mp4')
    parser.add_argument('--no-render', action='store_true', help='Export only the trajectory, without SAPIEN.')
    parser.add_argument('--show', action='store_true', help='Preview while exporting; q closes the preview.')
    args = parser.parse_args(argv)
    try:
        if args.max_frames <= 0:
            raise ValueError('--max-frames must be positive')
        inputs = [args.input_path, args.mano_model_path]
        if args.interhand_data_path:
            inputs.append(args.interhand_data_path)
        outputs = [args.output_path, args.output_video_path]
        output_set = {p.expanduser().resolve() for p in outputs}
        if len(output_set) != len(outputs) or output_set.intersection(
                p.expanduser().resolve() for p in inputs):
            raise ValueError('Input, model, trajectory and video paths must be different')
        if args.output_video_path.suffix.lower() != '.mp4':
            raise ValueError('--output-video-path must be .mp4')
        from modules.mano.motion import load_interhand, load_motion, validate_motion
        from modules.retargeting.position import retarget_motion
        from modules.common.trajectory_io import save_trajectory

        args.input_path = args.input_path.expanduser().resolve()
        if args.input_path.suffix.lower() == '.json':
            if not args.interhand_data_path:
                raise ValueError('InterHand JSON requires --interhand-data-path to identify recordings')
            motion = load_interhand(
                args.input_path, args.interhand_data_path.expanduser(), args.capture_id,
                args.sequence_name, args.start_frame, args.max_frames,
                args.fps if args.fps is not None else 30,
            )
        else:
            motion = load_motion(args.input_path)
            indices = motion['frame_indices']
            start = 0
            if args.start_frame is not None:
                matches = (indices == args.start_frame).nonzero()[0]
                if not len(matches):
                    raise ValueError('--start-frame is not available in this motion')
                start = int(matches[0])
            for key in ('poses', 'betas', 'frame_indices'):
                motion[key] = motion[key][start:start + args.max_frames]
            if args.fps is not None:
                motion['fps'] = args.fps
            motion = validate_motion(motion)
        print(f"[SOURCE] {motion.get('sequence_name', args.input_path.name)} | "
              f"{len(motion['poses'])} frames at {motion['fps']:g} FPS", flush=True)
        geometry, trajectory = retarget_motion(args.mano_model_path, motion, args.scale, args.smooth)
        trajectory['meta_data']['source_motion'] = str(args.input_path)
        save_trajectory(args.output_path, trajectory['human_data'],
                        trajectory['meta_data'], trajectory['data'])
        print(f'[SAVED] {args.output_path}', flush=True)
        if not args.no_render:
            from modules.visualization.mano_render import render_motion
            render_motion(geometry, trajectory, args.output_video_path, args.show)
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        parser.exit(1, f'[ERROR] {exc}\n')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
