"""Compare external mimic algorithms on the same recorded MANO motion."""
if __package__ in (None, ''):
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0,str(_Path(__file__).resolve().parents[2]))

import argparse
import os
from pathlib import Path
import subprocess
import sys

from modules.common.paths import add_dependency
add_dependency('dex')

from modules.common.paths import MANO_MODEL_PATH, MANO_SAMPLE_PATH
from modules.common.paths import OUTPUT_ROOT as WORKSPACE_OUTPUT_ROOT, ROOT, runtime_python
RETARGET_OUTPUT_ROOT = WORKSPACE_OUTPUT_ROOT / "retargeting"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-path',type=Path,default=MANO_SAMPLE_PATH)
    parser.add_argument('--mano-model-path',type=Path,default=MANO_MODEL_PATH)
    parser.add_argument('--methods',nargs='+',choices=['joint_angle','hybrid','ako','keyvector','dexpilot'],default=['joint_angle','hybrid','ako'])
    parser.add_argument('--output-dir',type=Path,default=RETARGET_OUTPUT_ROOT/'mimic_gaia')
    parser.add_argument('--mimic-python',type=Path,default=runtime_python('mimic'))
    parser.add_argument('--max-frames',type=int,default=180)
    parser.add_argument('--scale',type=float,default=1.4)
    parser.add_argument('--smooth',type=float,default=.15)
    parser.add_argument('--no-render',action='store_true',help='Export joint trajectories and timing reports only')
    parser.add_argument('--show',action='store_true',help='Preview each method while exporting its MP4')
    parser.add_argument('--strict',action='store_true')
    args = parser.parse_args(argv)
    try:
        import numpy as np
        from modules.mano.motion import load_motion, generate_mano_geometry
        from modules.common.trajectory_io import load_trajectory
        if args.max_frames <= 0:
            raise ValueError('--max-frames must be positive')
        args.output_dir = args.output_dir.expanduser().resolve()
        args.input_path = args.input_path.expanduser().resolve()
        args.mano_model_path = args.mano_model_path.expanduser().resolve()
        destinations = [args.output_dir/'mano_geometry.npz',args.output_dir/'human_keypoints.npz',
                        args.output_dir/'summary.json',args.output_dir/'summary.csv']
        destinations += [args.output_dir/f'{m}{ext}' for m in args.methods for ext in ('.pkl','.mp4')]
        if args.input_path in destinations or args.mano_model_path in destinations:
            raise ValueError('Source/model and generated outputs must have different paths')
        # Resolving bin/python follows the venv symlink into the base Python
        # installation and loses the venv's installed packages.
        python = args.mimic_python.expanduser().absolute()
        if not python.is_file():
            raise RuntimeError('mimic runtime missing; install the pinned mimic dependency and configure its runtime')
        motion = load_motion(args.input_path)
        for key in ('poses','betas','frame_indices'):
            motion[key] = motion[key][:args.max_frames]
        print('[MANO] Preparing shared geometry and keypoints',flush=True)
        geometry, points = generate_mano_geometry(args.mano_model_path,motion)
        args.output_dir.mkdir(parents=True,exist_ok=True)
        cache = args.output_dir/'human_keypoints.npz'
        provenance = {key:motion[key] for key in
                      ('sequence_name','source_dataset','capture_id','flat_hand_mean') if key in motion}
        provenance.update(source_motion=str(args.input_path),mano_model_path=str(args.mano_model_path))
        np.savez_compressed(cache,human_data=points,fps=motion['fps'],
                            original_frame_indices=motion['frame_indices'],**provenance)
        np.savez_compressed(args.output_dir/'mano_geometry.npz',**geometry)
        env = dict(os.environ,PYTHONNOUSERSITE='1',JAX_PLATFORMS='cpu')
        env.pop('PYTHONPATH',None)
        env.pop('PYTHONHOME',None)
        command = [str(python),str(ROOT/'modules/retargeting/retarget_mimic_gaia.py'),
                   '--input-path',str(cache),'--methods',*args.methods,
                   '--output-dir',str(args.output_dir),'--scale',str(args.scale),'--smooth',str(args.smooth)]
        if args.strict:
            command.append('--strict')
        subprocess.run(command,check=True,env=env)
        if not args.no_render:
            from modules.visualization.mano_render import render_motion
            for method in dict.fromkeys(args.methods):
                trajectory = load_trajectory(args.output_dir/f'{method}.pkl',require_robot=True)
                render_motion(geometry,trajectory,args.output_dir/f'{method}.mp4',show=args.show)
        print(f'[DONE] {args.output_dir}',flush=True)
    except (ImportError,OSError,RuntimeError,ValueError,KeyError,subprocess.CalledProcessError) as exc:
        parser.exit(1,f'[ERROR] {exc}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
