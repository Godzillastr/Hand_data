#!/usr/bin/env python3
"""Map recorded left-hand markers to Gaia; file I/O and offline display only."""
import argparse
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('MPLCONFIGDIR', '/tmp/gaia-retarget-matplotlib')

import numpy as np

from modules.retargeting.sparse_gaia import GaiaModel, load_session
from modules.retargeting.sparse_offline import file_sha256, retarget_session

from modules.common.paths import HAND_URDF_DIR
DEFAULT_URDF = HAND_URDF_DIR / "gaia_hand_left/urdf/gaiahand20_left.urdf"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--session', type=Path, required=True, help='已有采集会话目录')
    parser.add_argument('--urdf', type=Path, default=DEFAULT_URDF, help='Gaia 左手 URDF')
    parser.add_argument('--output', type=Path, help='输出目录，默认 datasets/retargeting/<会话名>_gaia_left')
    parser.add_argument('--mapping', type=Path, help='已保存的八点映射 JSON；默认输出目录/mapping.json')
    parser.add_argument('--setup', action='store_true', help='重新打开指尖映射/张手标定窗口')
    parser.add_argument('--setup-only', action='store_true', help='只保存映射，暂不生成轨迹')
    parser.add_argument('--inspect', action='store_true', help='只检查已有文件/点 ID，不拟合或显示')
    parser.add_argument('--fps', type=float, default=20., help='按接收时间抽样的最大输出帧率，默认 20')
    parser.add_argument('--no-show', action='store_true', help='生成轨迹后不打开回放窗口')
    parser.add_argument('--replay', action='store_true', help='回放已生成的 trajectory.npz，不重新拟合')
    parser.add_argument('--save-preview', type=Path, help='保存回放静态预览图，不打开窗口')
    args = parser.parse_args(argv)
    session = args.session.resolve()
    output = (args.output or ROOT/'output/retargeting'/f'{session.name}_gaia_left').resolve()
    mapping_path = (args.mapping or output/'mapping.json').resolve()
    if output.is_relative_to(session) or mapping_path.is_relative_to(session):
        parser.error('输出和映射文件不能放在原始会话中')
    if args.save_preview and args.save_preview.resolve().is_relative_to(session):
        parser.error('预览图不能写入原始采集会话')
    try:
        if args.inspect:
            recording = load_session(session)
            ids = sorted(set().union(*(frame.keys() for frame in recording['frames'])))
            print(json.dumps(dict(session=str(session), frames=len(recording['frames']),
                                  duration_s=float(recording['times'][-1]), marker_ids=ids,
                                  source_sha256=file_sha256(recording['source']),
                                  missing_mapping=not mapping_path.is_file()), indent=2, ensure_ascii=False))
            return 0
        model = GaiaModel(args.urdf)
        if args.replay:
            manifest = json.loads((output/'manifest.json').read_text())
            if manifest['urdf_sha256'] != file_sha256(model.urdf):
                raise ValueError('左手 URDF 与已生成轨迹的 URDF 不一致')
            with np.load(output/'trajectory.npz', allow_pickle=False) as bundle:
                trajectory = {key: bundle[key] for key in bundle.files}
        else:
            if args.setup or args.setup_only or not mapping_path.is_file():
                from modules.visualization.gaia_retarget_ui import setup_mapping
                mapping = setup_mapping(load_session(session), model, mapping_path)
                if mapping is None:
                    print('已取消；没有生成轨迹。')
                    return 0
            else:
                mapping = json.loads(mapping_path.read_text())
            if args.setup_only:
                print(f'已保存映射：{mapping_path}')
                return 0
            last_report = [0.]
            def report(done, total):
                now = time.monotonic()
                if now-last_report[0] > 2 or done == total:
                    print(f'离线拟合：{done}/{total}', flush=True)
                    last_report[0] = now
            trajectory = retarget_session(session, mapping, model, output, args.fps, report)
            manifest = trajectory['manifest']
            print(f'输出：{output}\n有效帧：{manifest["valid_frames"]}/{manifest["frames"]}；'
                  f'平均指尖误差：{manifest["mean_tip_error_mm"]} mm')
            if not manifest['valid_frames']:
                return 1
        if not args.no_show or args.save_preview:
            if args.save_preview:
                import matplotlib
                matplotlib.use('Agg')
            from modules.visualization.gaia_retarget_ui import show_trajectory
            show_trajectory(model, trajectory, args.save_preview)
        return 0
    except (ValueError, KeyError, OSError) as exc:
        print(f'无法完成离线重定向：{exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
