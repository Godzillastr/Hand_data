# -*- coding: utf-8 -*-
"""
config 模块 - 配置加载
优先使用 Cython 编译的 .so 文件，fallback 到 Python 源码
"""

import sys
from pathlib import Path

_root = Path(__file__).resolve().parent.parent
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

try:
    from lib.config_loader import (
        Config, ConfigLoader, BLEConfig,
        SensorConfig, VisualizationConfig, DataCollectionConfig,
        get_config, Tactile_Config,
    )
except (ImportError, ModuleNotFoundError):
    from config.config_loader import (
        Config, ConfigLoader, BLEConfig,
        SensorConfig, VisualizationConfig, DataCollectionConfig,
        get_config, Tactile_Config,
    )

__all__ = [
    "Config", "ConfigLoader", "BLEConfig",
    "SensorConfig", "VisualizationConfig", "DataCollectionConfig",
    "get_config", "Tactile_Config",
]
