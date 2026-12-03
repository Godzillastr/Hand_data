"""Draw MediaPipe body keypoints on one still image."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import argparse
from workflow._runner import run_module


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('--python', help='覆盖 config/runtime.json 中的标注解释器')
    arguments = sys.argv[1:] if argv is None else list(argv)
    if '--help' in arguments or '-h' in arguments:
        from importlib import import_module
        return import_module('modules.vision.pose_image').main(['--help'])
    args, remaining = parser.parse_known_args(arguments)
    return run_module('modules.vision.pose_image', remaining, 'vision', args.python)


if __name__ == '__main__':
    raise SystemExit(main())
