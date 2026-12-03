"""Retarget an existing keypoint PKL/NPZ using established dex algorithms."""
import argparse
from pathlib import Path
from modules.common.paths import OUTPUT_ROOT

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-path', '--human-joint-path', required=True)
    parser.add_argument('--output-path', default=str(OUTPUT_ROOT / 'retargeting/keypoints.pkl'))
    parser.add_argument('--robot-name', default='gaia')
    parser.add_argument('--retargeting-type', choices=['position', 'vector', 'dexpilot'], default='position')
    parser.add_argument('--hand-type', choices=['left', 'right'])
    parser.add_argument('--position-scale', type=float, default=1.4)
    args = parser.parse_args(argv)
    from modules.retargeting.retarget_from_pickle import main as retarget
    from modules.retargeting.video_pipeline import RobotName, RetargetingType, HandType
    retarget(args.input_path, args.output_path, RobotName[args.robot_name],
             RetargetingType[args.retargeting_type],
             HandType[args.hand_type] if args.hand_type else None, args.position_scale)
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
