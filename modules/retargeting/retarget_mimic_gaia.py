"""Run upstream mimic methods on wrist-local Gaia-oriented 21-point trajectories."""
if __package__ in (None, ''):
    import sys as _sys
    from pathlib import Path as _Path
    _sys.path.insert(0,str(_Path(__file__).resolve().parents[2]))

import argparse
import csv
import json
from pathlib import Path
import sys

from modules.common.paths import add_dependency
add_dependency('dex')

from modules.common.paths import OUTPUT_ROOT as WORKSPACE_OUTPUT_ROOT
RETARGET_OUTPUT_ROOT = WORKSPACE_OUTPUT_ROOT / "retargeting"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-path',type=Path,default=RETARGET_OUTPUT_ROOT/'mano_demo/gaia_motion.pkl')
    parser.add_argument('--methods',nargs='+',choices=['joint_angle','hybrid','ako','keyvector','dexpilot'],default=['joint_angle','hybrid','ako'])
    parser.add_argument('--output-dir',type=Path,default=RETARGET_OUTPUT_ROOT/'mimic_gaia')
    parser.add_argument('--max-frames',type=int)
    parser.add_argument('--fps',type=float)
    parser.add_argument('--scale',type=float,default=1.4)
    parser.add_argument('--smooth',type=float,default=.15)
    parser.add_argument('--strict',action='store_true',help='Stop on an unsuccessful SLSQP status; otherwise record it in the report')
    args = parser.parse_args(argv)
    try:
        import numpy as np
        from modules.common.trajectory_io import load_trajectory, save_trajectory
        from modules.retargeting.mimic_backend import retarget_sequence
        args.input_path = args.input_path.expanduser().resolve()
        args.output_dir = args.output_dir.expanduser().resolve()
        outputs = [args.output_dir/f'{m}.pkl' for m in args.methods]
        outputs += [args.output_dir/'summary.json',args.output_dir/'summary.csv']
        if args.input_path in outputs:
            raise ValueError('Input and output paths must be different')
        if args.max_frames is not None and args.max_frames <= 0:
            raise ValueError('--max-frames must be positive')
        original_meta = {}
        if args.input_path.suffix == '.npz':
            with np.load(args.input_path,allow_pickle=False) as source:
                points = source['human_data'].copy()
                fps = float(source['fps']) if 'fps' in source else 30.
                if 'original_frame_indices' in source:
                    original_meta['original_frame_indices'] = source['original_frame_indices'].copy()
                for key in ('sequence_name','source_dataset','capture_id','source_motion','mano_model_path','flat_hand_mean'):
                    if key in source:
                        original_meta[key] = source[key].item()
        else:
            source = load_trajectory(args.input_path,require_human=True)
            points = source['human_data']
            original_meta = source['meta_data']
            fps = original_meta['fps']
        points = points[:args.max_frames]
        fps = args.fps if args.fps is not None else fps
        args.output_dir.mkdir(parents=True,exist_ok=True)
        summary = []
        for method in dict.fromkeys(args.methods):
            print(f'[RUN] mimic {method}: {len(points)} frames',flush=True)
            result = retarget_sequence(points,method=method,fps=fps,scale=args.scale,
                                       smooth=args.smooth,strict=args.strict,
                                       model_dir=args.output_dir/'model')
            meta = result['meta_data']
            for key in ('sequence_name','source_dataset','capture_id','source_motion','mano_model_path','flat_hand_mean'):
                if key in original_meta:
                    meta[key] = original_meta[key]
            if 'original_frame_indices' in original_meta:
                meta['original_frame_indices'] = np.asarray(original_meta['original_frame_indices'])[:len(points)]
            # Preserve sparse source timing when consuming an existing trajectory.
            if 'frame_indices' in original_meta:
                meta['frame_indices'] = np.asarray(original_meta['frame_indices'])[:len(points)]
                meta['source_frame_count'] = original_meta['source_frame_count']
            meta['source_input'] = str(args.input_path)
            path = args.output_dir/f'{method}.pkl'
            save_trajectory(path,result['human_data'],meta,result['data'])
            times = np.asarray(meta['solve_time_ms'])
            warm = times[1:] if len(times)>1 else np.array([])
            row = dict(method=method,frames=len(points),fps=fps,
                       first_call_ms=float(times[0]),
                       subsequent_p50_ms=float(np.median(warm)) if len(warm) else None,
                       subsequent_p95_ms=float(np.percentile(warm,95)) if len(warm) else None,
                       solver_unsuccessful_frames=int(np.count_nonzero(np.logical_not(meta['solver_success']))),
                       clipped_controls=int(np.sum(meta['clipped_controls'])))
            summary.append(row)
            print(f'[SAVED] {path} | unsuccessful solver statuses: {row["solver_unsuccessful_frames"]}',flush=True)
        (args.output_dir/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
        with (args.output_dir/'summary.csv').open('w',newline='') as stream:
            writer = csv.DictWriter(stream,fieldnames=list(summary[0]))
            writer.writeheader(); writer.writerows(summary)
    except (ImportError,OSError,RuntimeError,ValueError,KeyError) as exc:
        parser.exit(1,f'[ERROR] {exc}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
