#! coding:utf-8
"""
触觉手套单手蓝牙数据接收演示 - 连接一只手套，终端打印数据。

用法:
    python examples/ble_single_hand_demo.py
    python examples/ble_single_hand_demo.py --name TG012_L
    python examples/ble_single_hand_demo.py --address 0C:3D:5E:16:43:78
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
    parser = argparse.ArgumentParser(description="触觉手套蓝牙数据接收")
    parser.add_argument(
        "--address", default=None, help="蓝牙 MAC 地址，如 0C:3D:5E:16:43:78"
    )
    parser.add_argument(
        "--name", default=None, help="蓝牙设备名称，如 TG001_L"
    )
    args = parser.parse_args()

    config = get_config()
    ble_cfg = config.ble

    address = args.address
    device_name = args.name or ble_cfg.name

    if not address and not device_name:
        print("[错误] 必须提供 --address 或 --name 至少一项")
        return

    print(f"[信息] 连接参数: address={address or '未指定'}, name={device_name}")

    # 创建接收器并连接
    ble = StableBLEReceiver(
        uuid=ble_cfg.notify_uuid,
        address=address,
        device_name=device_name,
        connect_timeout=ble_cfg.connect_timeout,
    )

    print(f"[信息] 正在连接...")
    if not ble.connect():
        print("[错误] 首次连接超时，后台仍在尝试重连")

    print(f"\n[信息] 已连接，按 Ctrl+C 停止\n")

    last_print = 0
    
    try:
        while True:
            now = time.time()
            if not ble.connected:
                time.sleep(0.1)
                continue
            frame = ble.get_data()
            if frame:
                ts = now - last_print
                fps = 1.0 / ts if ts > 0 and last_print > 0 else 0
                print(f"[{time.strftime('%H:%M:%S')}] (fps:{fps:.1f}): {frame}...")
                last_print = now
            time.sleep(0.001)
    except KeyboardInterrupt:
        print("\n[信息] 用户中断")
    finally:
        ble.stop()
        print("[信息] 已停止")


if __name__ == "__main__":
    main()
