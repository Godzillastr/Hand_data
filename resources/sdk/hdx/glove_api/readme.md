# glove_api 使用说明

提供 BLE 蓝牙触觉传感器数据接收功能。

## 导入方式

需要先将 `sdk/` 目录加入 Python 路径：

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk"))

from glove_api import StableBLEReceiver
```

## StableBLEReceiver 类

稳定蓝牙接收器，支持自动重连、看门狗检测、A5 固定帧协议解析。支持按 MAC 地址和/或蓝牙名称连接。

### 构造函数

```python
StableBLEReceiver(
    uuid,                  # 必填，Notify 特征 UUID
    address=None,          # 蓝牙 MAC 地址（与 device_name 至少填一个）
    device_name=None,      # 蓝牙设备名称（与 address 至少填一个）
    connect_timeout=15,    # 连接超时（秒）
)
```

### 连接策略

1. 同时传入 `address` 和 `device_name`：优先按地址连接，地址连接失败后按名称重试
2. 仅传入 `address`：只按 MAC 地址连接
3. 仅传入 `device_name`：只按蓝牙名称扫描连接
4. 都不传：报错退出

所有模式均支持断开后自动重连（指数退避，最大10秒）。

### 公开方法

#### `connect() -> bool`

连接蓝牙设备并启动数据接收。连接成功后会自动向 Write 特征发送连接保持指令。断开后自动重连（指数退避，最大10秒）。

**返回值：**
- `True`: 连接成功
- `False`: 连接超时（后台仍在尝试重连）

**示例：**
```python
# 按名称连接
ble = StableBLEReceiver(
    uuid="0000fff1-0000-1000-8000-00805f9b34fb",
    device_name="HANDX_TACTILE"
)

# 按地址连接
ble = StableBLEReceiver(
    uuid="0000fff1-0000-1000-8000-00805f9b34fb",
    address="0C:3D:5E:16:43:78"
)

if ble.connect():
    print("连接成功")
else:
    print("连接超时，后台仍在尝试")
```

---

#### `get_data() -> list | None`

获取一帧解析后的 ADC 数据。

**返回值：**
- `list`: 45 个字符串值的列表（对应 45 个触觉传感器点）
- `None`: 当前无可用数据

**示例：**
```python
# 主循环中轮询获取数据
while True:
    data = ble.get_data()
    if data:
        print(f"ADC 数据: {data}")
    time.sleep(0.01)  # 约100Hz采样
```

**注意：** 每次调用会返回并清空当前帧数据，如需保留请自行拷贝。

---

#### `stop() -> None`

停止蓝牙接收器并释放资源（断开蓝牙连接、停止各线程）。

**示例：**
```python
ble.stop()
print("接收器已停止")
```

---

#### `print_stats() -> None`

打印当前运行统计信息（已解析帧数）。每秒最多打印一次，避免刷屏。

**示例：**
```python
# 在主循环中定期调用
ble.print_stats()
```

---

### 属性（只读）

| 属性 | 类型 | 说明 |
|------|------|------|
| `address` | str/None | 蓝牙 MAC 地址 |
| `uuid` | str | Notify 特征 UUID |
| `device_name` | str | 设备名称 |
| `running` | bool | 是否正在运行 |
| `connected` | bool | 当前是否已连接 |

---

## 完整使用示例

```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import time
from glove_api import StableBLEReceiver
from config.config_loader import get_config

def main():
    config = get_config()

    # 创建接收器实例 - 按名称连接
    ble = StableBLEReceiver(
        uuid=config.ble.notify_uuid,
        device_name=config.ble.name,
        connect_timeout=config.ble.connect_timeout,
    )

    # 连接设备
    print("正在连接蓝牙设备...")
    if not ble.connect():
        print("连接超时，后台仍在尝试")

    print("连接成功，开始接收数据")

    try:
        frame_count = 0
        start_time = time.time()

        # 主循环
        while True:
            data = ble.get_data()
            if data:
                frame_count += 1

                # 每秒计算并打印帧率
                elapsed = time.time() - start_time
                if elapsed >= 1.0:
                    fps = frame_count / elapsed
                    print(f"帧率: {fps:.1f} Hz, 数据长度: {len(data)}")
                    frame_count = 0
                    start_time = time.time()

            # 定期打印统计
            ble.print_stats()

            time.sleep(0.001)  # 避免 CPU 满载

    except KeyboardInterrupt:
        print("\n用户中断")

    finally:
        ble.stop()
        print("程序已退出")


if __name__ == "__main__":
    main()
```

## 数据帧格式

设备通过 BLE Notify 发送固定 95 字节数据：

```
[0xA5][LEN_H][LEN_L][CMD][90字节ADC数据(大端)][CHECKSUM]
```

| 字段 | 长度 | 说明 |
|------|------|------|
| HEADER | 1 字节 | 帧头，固定 0xA5 |
| LEN | 2 字节 | 帧长度，固定 0x005F (95) |
| CMD | 1 字节 | 命令字，固定 0x03 |
| ADC | 90 字节 | 45 个 16bit 无符号整数（大端） |
| CHECKSUM | 1 字节 | 校验和 = sum(frame[0..93]) & 0xFF |

`get_data()` 返回的列表包含 45 个字符串值，对应 45 个触觉传感器点，ADC 范围 0-4095。

## 错误处理

```python
from glove_api import StableBLEReceiver
import asyncio

ble = StableBLEReceiver(
    uuid="0000fff1-0000-1000-8000-00805f9b34fb",
    device_name="HANDX_TACTILE",
)

try:
    if not ble.connect():
        print("连接超时，后台仍在尝试重连")
except asyncio.TimeoutError:
    print("错误: 连接超时")
except Exception as e:
    print(f"错误: {e}")
```

## 内部机制

- **连接超时**: 默认 15 秒，可通过 `connect_timeout` 参数调整
- **自动重连**: 断开后自动重连，指数退避（基础3秒，最大10秒）
- **看门狗**: 检测 5 秒无数据打印警告
- **连接保持**: 连接成功后自动向 Write 特征 `0000fff2-0000-1000-8000-00805f9b34fb` 发送 `0x01`
- **解析线程**: 独立线程处理 BLE 数据分包/粘包
- **名称扫描**: 当地址连接失败时，自动按设备名称重新扫描
