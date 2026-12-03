# coding: utf-8
import re
import yaml
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, field_validator, model_validator


class BLEConfig(BaseModel):
    name: str = "TG001_L"
    notify_uuid: str = "0000fff1-0000-1000-8000-00805f9b34fb"
    heartbeat_interval: int = 10
    reconnect_interval: int = 3
    heartbeat_write: bool = False
    connect_timeout: int = 25

    @field_validator("notify_uuid")
    @classmethod
    def validate_uuid(cls, v: str) -> str:
        if not re.match(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", v):
            raise ValueError(f"Invalid UUID format: {v}")
        return v.lower()


class SensorConfig(BaseModel):
    num_sensors: int = 5
    sensor_shape: tuple[int, int] = (3, 3)
    display_shape: tuple[int, int] = (15, 15)
    min_pressure_threshold: int = 50
    max_pressure_for_scaling: int = 3000
    min_arrow_length: float = 1.0
    max_arrow_length: float = 40.0
    calibration_time: int = 6
    
    @field_validator("num_sensors", "min_pressure_threshold", "max_pressure_for_scaling", mode="before")
    @classmethod
    def ensure_positive_int(cls, v) -> int:
        return int(v)

    @field_validator("sensor_shape", "display_shape", mode="before")
    @classmethod
    def ensure_tuple(cls, v) -> tuple:
        return tuple(v)


class VisualizationConfig(BaseModel):
    hand_model: str = ""
    mesh_reduction_factor: float = 0.95
    timeout: int = 1

    @field_validator("mesh_reduction_factor")
    @classmethod
    def validate_range(cls, v: float) -> float:
        if not 0 < v <= 1:
            raise ValueError(f"mesh_reduction_factor must be in (0, 1], got {v}")
        return float(v)


class DataCollectionConfig(BaseModel):
    output_dir: str = "datasets"
    jpeg_quality: int = 95

    @field_validator("jpeg_quality")
    @classmethod
    def validate_quality(cls, v: int) -> int:
        if not 1 <= v <= 100:
            raise ValueError(f"jpeg_quality must be in [1, 100], got {v}")
        return int(v)


class Config(BaseModel):
    ble: BLEConfig = BLEConfig()
    sensor: SensorConfig = SensorConfig()
    visualization: VisualizationConfig = VisualizationConfig()
    data_collection: DataCollectionConfig = DataCollectionConfig()

    @model_validator(mode="after")
    def resolve_hand_model_path(self) -> "Config":
        hand_model = self.visualization.hand_model
        if hand_model:
            p = Path(hand_model)
            if not p.is_absolute():
                self.visualization.hand_model = str(
                    Path(__file__).parent.parent / hand_model
                )
        return self


class ConfigLoader:
    _instance: Optional["ConfigLoader"] = None
    _config: Optional[Config] = None

    def __new__(cls) -> "ConfigLoader":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if self._config is None:
            self._config = self._load()

    # ------------------------------------------------------------------ #
    #  内部加载
    # ------------------------------------------------------------------ #
    def _load(self) -> Config:
        # 支持从 config/ 或 lib/ (编译后) 目录加载
        _dir = Path(__file__).parent
        candidates = [
            _dir / "default.yaml",                     # 同目录 (config/ 或 lib/)
            _dir.parent / "config" / "default.yaml",   # 兄弟 config/ 目录
        ]
        config_path = None
        for p in candidates:
            if p.exists():
                config_path = p
                break
        if config_path is None:
            raise FileNotFoundError(f"配置文件不存在，已搜索: {[str(p) for p in candidates]}")

        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        if not raw:
            raise ValueError("配置文件为空")

        return Config.model_validate(raw)

    # ------------------------------------------------------------------ #
    #  公开接口
    # ------------------------------------------------------------------ #
    @property
    def config(self) -> Config:
        return self._config

    def get_config(self) -> Config:
        """返回当前已加载的配置（单例）。"""
        return self._config

    def reload(self) -> Config:
        """重新从磁盘加载并返回新配置。"""
        self._config = self._load()
        return self._config


# ---------------------------------------------------------------------- #
#  快捷函数
# ---------------------------------------------------------------------- #
def get_config() -> Config:
    return ConfigLoader().get_config()


Tactile_Config = get_config()


if __name__ == "__main__":
    print(f"ble.name: {Tactile_Config.ble.name}")
    print(f"ble.notify_uuid: {Tactile_Config.ble.notify_uuid}")