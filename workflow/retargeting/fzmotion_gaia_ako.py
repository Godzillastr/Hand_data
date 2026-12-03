"""Saved FZMotion right-hand skeletons to Gaia using the configured AKO runtime."""
import argparse
from pathlib import Path
import sys

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def main(argv=None):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--python', help='覆盖 config/runtime.json 中的 mimic 解释器')
    args, remaining = parser.parse_known_args(argv)
    if '--help' in remaining or '-h' in remaining:
        parser.print_help()
        from modules.retargeting.fzmotion_gaia import main as help_main
        return help_main(['--help'])
    from workflow._runner import run_module
    return run_module('modules.retargeting.fzmotion_gaia', remaining, 'mimic', args.python)


if __name__ == '__main__':
    raise SystemExit(main())
