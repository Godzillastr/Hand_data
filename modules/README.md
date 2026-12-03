# 业务模块

| 模块 | 职责 | 主要依赖 |
| --- | --- | --- |
| `mocap` | FZMotion 接收、fmdata 解析、离线滤波 | 采集时加载 ZeroMQ/Protobuf；读取和滤波使用 NumPy |
| `glove` | A5 帧校验与解码、BLE 通知接收 | 协议解码仅标准库；连接时才加载 Bleak |
| `retargeting` | Position、Vector、DexPilot 和 mimic 业务适配及轨迹生成 | 原 dex 核心库、机器人资产、可选 mimic 环境 |
| `mano` | 已有 MANO 动作文件校验、几何计算、现有演示 | NumPy、可选 SMPL-X/Torch，使用 dex_retarget 环境 |
| `visualization` | 已保存动捕、触觉及联合记录的展示 | NumPy、Matplotlib、桌面 Tk；旧 fmdata 浏览器入口也保留 |
| `vision` | 单张图片的 MediaPipe 身体关键点骨架标注 | mediapipe Tasks API、OpenCV；使用 `vision` 环境 |
| `common` | 路径、采样记录、录制、时间配对、离线读写与播放时钟 | 按功能延迟加载，基本路径配置只使用标准库 |

workflow → 业务模块 → 底层 SDK/算法库。离线展示只依赖记录读取和时间轴，不依赖采集接收器。

`common/capture.py` 编排采集会话；两种接收器分别位于 `glove/receiver.py` 与 `mocap/receiver.py`。
`common/recordings.py` 读取离线记录；`common/timeline.py` 控制回放时间；`visualization/replay.py` 共享三种窗口布局和控件。
MATLAB/ROS 或机械手实时控制不属于这些正式 workflow。

第三方核心位于 `third_party/dex_retargeting/src/dex_retargeting`，mimic 上游位于 `third_party/mimic_retargeter_lab`；SDK 描述文件在 `resources/sdk/hdx`，机器人 URDF 在 `resources/robots/hands`。
业务模块通过 `common/paths.py` 和 `config/runtime.json` 定位这些资源。缺少对应环境或模型时，只影响需要该依赖的任务。

`Hawor-project/` 与 `handtest/` 已删除，当前模块不依赖它们，也不再提供原 HaWoR 视频提取入口。

共享渲染实现位于 `visualization/mano_render.py` 与 `visualization/robot_render.py`，单手检测位于 `common/single_hand_detector.py`。
身体关键点标注位于 `vision/pose_image.py`，使用 MediaPipe Tasks API 与 `resources/models/` 下的 Pose 模型，只处理单张图片。当前模块不依赖已删除的三个旧工程根目录。
