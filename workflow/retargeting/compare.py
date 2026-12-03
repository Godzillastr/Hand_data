"""Compare mimic algorithms on MANO motion."""
import sys
from pathlib import Path
if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import argparse
from workflow._runner import run_module

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('--python', help='Override configured interpreter')
    parser.add_argument('--render', action='store_true', help='Render MP4 after retargeting')
    if '--help' in (sys.argv[1:] if argv is None else argv):
        from importlib import import_module
        parser.print_help()
        return import_module('modules.retargeting.compare_mimic_gaia').main(['--help'])
    args, remaining = parser.parse_known_args(argv)
    if args.render and '--no-render' in remaining:
        parser.error('--render and --no-render cannot be combined')
    if not args.render and '--no-render' not in remaining:
        remaining.append('--no-render')
    return run_module('modules.retargeting.compare_mimic_gaia', remaining, 'retargeting', args.python)

if __name__ == '__main__':
    sys.exit(main())
