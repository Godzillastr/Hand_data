"""Run calibrated RM65 recording analysis in the existing mimic environment."""
import argparse
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--python', help='覆盖 mimic 解释器')
    args, remaining = parser.parse_known_args(argv)
    if '--help' in remaining or '-h' in remaining:
        from modules.retargeting.rm65_recording import main as business_main
        return business_main(['--help'])
    from workflow._runner import run_module
    return run_module('modules.retargeting.rm65_recording', remaining, 'mimic', args.python)


if __name__ == '__main__':
    raise SystemExit(main())
