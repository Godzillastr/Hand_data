# -*- coding: utf-8 -*-
"""
glove_api 模块 - 对外提供触觉传感器 BLE 数据接收接口
优先使用 Cython 编译的 .so 文件， fallback 到 Python 源码
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

try:
    from lib.data_receive import StableBLEReceiver
    print("[信息] 使用 Cython 编译的 .so 文件")
except (ImportError, ModuleNotFoundError):
    from src.data_receive import StableBLEReceiver
    print("[信息] 使用 Python 源码")

__all__ = [
    "StableBLEReceiver",
]
