#! coding:utf-8
"""
触觉手套双手蓝牙数据接收演示 - 同时连接左右两只手套，终端并行打印数据。

用法:
    python examples/ble_dual_hand_demo.py
    python examples/ble_dual_hand_demo.py --left-name TG012_L --right-name TG012_R
    python examples/ble_dual_hand_demo.py --left-addr C8:17:F5:A3:7B:06 --right-addr D4:22:A6:B1:3C:8F
    python examples/ble_dual_hand_demo.py --left-name TG012_L --right-addr D4:22:A6:B1:3C:8F
"""

import argparse
import os
import sys
import time
from pathlib import Path


def _find_sdk_dir():
    """自适应查找 SDK 目录"""
    env_path = os.environ.get("HDX_TACTILE_SDK_PATH", "")
    if env_path:
        p = Path(env_path).resolve()
        if (p / "glove_api").exists():
            return p
    script_dir = Path(__file__).resolve().parent
    for parent in [script_dir.parent, *script_dir.parents]:
        candidate = parent / "sdk"
        if (candidate / "glove_api").exists():
            return candidate
    try:
        import glove_api
        return None
    except ImportError:
        pass
    return None


_sdk_dir = _find_sdk_dir()
if _sdk_dir and str(_sdk_dir) not in sys.path:
    sys.path.insert(0, str(_sdk_dir))

from glove_api import StableBLEReceiver
from config.config_loader import get_config


def main():
    parser = argparse.ArgumentParser(description="触觉手套双手蓝牙数据接收演示")
    left_group = parser.add_argument_group("左手套参数")
    left_group.add_argument(
        "--left-addr", default=None, help="左手套蓝牙 MAC 地址"
    )
    left_group.add_argument(
        "--left-name", default=None, help="左手套蓝牙设备名称，如 TG012_L"
    )
    right_group = parser.add_argument_group("右手套参数")
    right_group.add_argument(
        "--right-addr", default=None, help="右手套蓝牙 MAC 地址"
    )
    right_group.add_argument(
        "--right-name", default=None, help="右手套蓝牙设备名称，如 TG012_R"
    )
    args = parser.parse_args()

    config = get_config()
    ble_cfg = config.ble

    # 至少需要一只手的连接信息
    left_id = args.left_addr or args.left_name
    right_id = args.right_addr or args.right_name
    if not left_id and not right_id:
        print("[错误] 必须提供左手或右手至少一只的连接参数 (--left-addr/--left-name 或 --right-addr/--right-name)")
        return

    # 创建接收器
    receivers = {}
    for side, addr, name in [
        ("左手", args.left_addr, args.left_name),
        ("右手", args.right_addr, args.right_name),
    ]:
        if not addr and not name:
            continue
        ble = StableBLEReceiver(
            uuid=ble_cfg.notify_uuid,
            address=addr,
            device_name=name,
            connect_timeout=ble_cfg.connect_timeout,
        )
        receivers[side] = ble
        print(f"[信息] {side} 连接参数: address={addr or '未指定'}, name={name or '未指定'}")

    # 连接所有手套
    print("[信息] 正在连接...")
    for side, ble in receivers.items():
        connected = ble.connect()
        if connected:
            print(f"[信息] {side} 已连接")
        else:
            print(f"[警告] {side} 首次连接超时，后台仍在尝试重连")

    print("\n[信息] 双手模式已启动，按 Ctrl+C 停止\n")

    last_print = {side: 0 for side in receivers}

    try:
        while True:
            now = time.time()
            for side, ble in receivers.items():
                if not ble.connected:
                    continue
                frame = ble.get_data()
                if frame:
                    ts = now - last_print[side]
                    fps = 1.0 / ts if ts > 0 and last_print[side] > 0 else 0
                    last_print[side] = now
                    print(f"[{time.strftime('%H:%M:%S')}] {side} (fps:{fps:.1f}): {frame[:6]}...")
            time.sleep(0.001)
    except KeyboardInterrupt:
        print("\n[信息] 用户中断")
    finally:
        for side, ble in receivers.items():
            ble.stop()
            print(f"[信息] {side} 已停止")


if __name__ == "__main__":
    main()
