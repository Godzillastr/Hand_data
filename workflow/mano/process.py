"""Generate existing MANO geometry NPZ from a motion NPZ."""
import sys
from pathlib import Path
if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import argparse
from workflow._runner import run_module

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, add_help=False)
    parser.add_argument('--python', help='Override configured interpreter')
    if '--help' in (sys.argv[1:] if argv is None else argv):
        from importlib import import_module
        parser.print_help()
        return import_module('modules.mano.process').main(['--help'])
    args, remaining = parser.parse_known_args(argv)
    return run_module('modules.mano.process', remaining, 'mano', args.python)

if __name__ == '__main__':
    sys.exit(main())
