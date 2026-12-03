"""Offline display, with explicit live recording for the combined entry."""

import argparse
import math
import sys
from pathlib import Path

from workflow._runner import run_module


def positive(value):
    value = float(value)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("需要大于零的有限数值")
    return value


def main(view, argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if view == "combined" and "--live" in argv:
        if any(option == "--input" or option.startswith("--input=") for option in argv):
            argparse.ArgumentParser().error("--live 用于新录制，不能与离线 --input 同时使用")
        from workflow.capture._entry import main as capture_main
        return capture_main("combined", [option for option in argv if option != "--live"] + ["--live-tactile"])
    parser = argparse.ArgumentParser(description=f"{view} 离线数据展示（不连接设备）",
        epilog=("实时录制并显示触觉：本入口 --live --name TG124-R --mocap-host 169.254.51.77；"
                "--live --help 查看采集参数" if view == "combined" else None))
    parser.add_argument("--input", type=Path, required=True, help="离线文件或采集会话目录")
    parser.add_argument("--start", type=float, default=0, help="起始秒数，默认 0")
    parser.add_argument("--speed", type=positive, default=1, help="播放倍速")
    parser.add_argument("--fps", type=positive, default=20, help="界面刷新率")
    parser.add_argument("--paused", action="store_true", help="初始暂停")
    parser.add_argument("--hide-markers", action="store_true", help="隐藏独立散点，只显示刚体和骨架")
    parser.add_argument("--skeleton-space", choices=("world", "local"), help="骨架模式覆盖：world 绝对 / local 相对")
    parser.add_argument("--vmax", type=positive, help="ADC 色标上限")
    parser.add_argument("--save-preview", type=Path, help="只导出 PNG 到指定目录，不打开窗口")
    parser.add_argument("--python", help="覆盖 config/runtime.json 中的展示解释器")
    args = parser.parse_args(argv)
    if not math.isfinite(args.start) or args.start < 0:
        parser.error("--start 必须是非负有限秒数")
    forwarded = ["--input", str(args.input.expanduser().absolute()), "--start", str(args.start),
                 "--speed", str(args.speed), "--fps", str(args.fps)]
    if args.paused:
        forwarded.append("--paused")
    if args.hide_markers:
        forwarded.append("--hide-markers")
    if args.skeleton_space:
        forwarded.extend(("--skeleton-space", args.skeleton_space))
    if args.vmax:
        forwarded.extend(("--vmax", str(args.vmax)))
    if args.save_preview:
        forwarded.extend(("--save-preview", str(args.save_preview.expanduser().absolute())))
    module = "modules.visualization." + ("combined" if view == "combined" else view)
    return run_module(module, forwarded, "display", args.python)
