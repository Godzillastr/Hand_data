"""Shared collection launchers; independent modes never start the other source."""

import argparse
from pathlib import Path

from modules.common.paths import OUTPUT_ROOT
from workflow._runner import run_module


def main(mode, argv=None):
    parser = argparse.ArgumentParser(description=f"{mode} 数据录制", add_help=False)
    parser.add_argument("--python", help="覆盖 config/runtime.json 中的采集解释器")
    args, remaining = parser.parse_known_args(argv)
    flags = {"mocap": "--mocap-only", "glove": "--glove-only", "combined": None}
    flag = flags[mode]
    if any(option in remaining for option in ("--mocap-only", "--glove-only")):
        parser.error("请通过对应 workflow 选择采集源，不要额外指定单路模式")
    if "--help" in remaining or "-h" in remaining:
        from modules.common.capture import main as capture_main
        parser.print_help()
        return capture_main(["--help"])
    has_output = any(option == "--output" or option.startswith("--output=") for option in remaining)
    if not has_output:
        remaining.extend(("--output", str(OUTPUT_ROOT / mode)))
    if flag:
        remaining.append(flag)
    return run_module("modules.common.capture", remaining, "capture", args.python,
                      wait_on_interrupt="--live-tactile" in remaining)
