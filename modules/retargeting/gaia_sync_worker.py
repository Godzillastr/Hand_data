"""Run the designated hardware cells of the companion notebook, in the SDK runtime."""
import argparse
import json
import socket
import sys
import traceback

from modules.common.paths import ROOT
from modules.retargeting.gaia_sync import JsonChannel, SyncCancelled

NOTEBOOK = ROOT / 'notebooks/replay_gaia_ako_sync.ipynb'


def notebook_cells():
    document = json.loads(NOTEBOOK.read_text(encoding='utf-8'))
    selected = {}
    for cell in document['cells']:
        if cell['cell_type'] != 'code':
            continue
        for tag in cell.get('metadata', {}).get('tags', []):
            if tag in ('sync-definitions', 'sync-entry'):
                if tag in selected:
                    raise ValueError(f'同步 Notebook 有重复入口：{tag}')
                selected[tag] = ''.join(cell['source'])
    if set(selected) != {'sync-definitions', 'sync-entry'}:
        raise ValueError('同步 Notebook 缺少具名定义/入口代码格')
    return selected


def load_notebook_definitions():
    namespace = dict(__name__='gaia_sync_notebook', __file__=str(NOTEBOOK))
    exec(compile(notebook_cells()['sync-definitions'], str(NOTEBOOK) + ':sync-definitions', 'exec'), namespace)
    return namespace


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fd', required=True, type=int)
    parser.add_argument('--options', required=True)
    args = parser.parse_args(argv)
    channel = JsonChannel(socket.socket(fileno=args.fd))
    try:
        namespace = load_notebook_definitions()
        namespace.update(SYNC_OPTIONS=json.loads(args.options), SYNC_CHANNEL=channel)
        exec(compile(notebook_cells()['sync-entry'], str(NOTEBOOK) + ':sync-entry', 'exec'), namespace)
        channel.send(dict(type='finished', result=namespace['SYNC_RESULT']))
        return 0
    except BaseException as exc:
        try:
            channel.send(dict(type='cancelled' if isinstance(exc, SyncCancelled) else 'failed',
                              error=str(exc), cleanup_errors=getattr(exc, 'cleanup_errors', [])))
        except OSError:
            pass
        traceback.print_exc(file=sys.stderr)
        return 130 if isinstance(exc, (SyncCancelled, KeyboardInterrupt)) else 1
    finally:
        channel.close()


if __name__ == '__main__':
    raise SystemExit(main())
