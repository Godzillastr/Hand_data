# 文件迁移对照

工程已完成独立目录整理，正式命令见根 [README](../README.md) 和 [工作流导航](../workflow/README.md)。`HandSDK/`、`hdx_tactile_glove-main/`、`dex-retargeting/` 已删除；当前运行不依赖它们。此前已删除的 `Hawor-project/`、`handtest/` 也不再依赖，视频提取后端不在现有功能范围内。

| 原位置 | 当前位置 |
| --- | --- |
| dex `src/dex_retargeting` 与内置配置 | `third_party/dex_retargeting/src/dex_retargeting` |
| mimic 上游 | `third_party/mimic_retargeter_lab` |
| dex 机器人资产 | `resources/robots/hands` |
| 手套工程 SDK 源码、协议、描述文件与模型 | `resources/sdk/hdx` |
| HandSDK 已有安装包 | `resources/sdk/hand/packages` |
| 厂商 SDK 压缩包 | `resources/sdk/vendor_packages` |
| `HandSDK/hand_test.ipynb` | `notebooks/hand_test.ipynb` |
| 手套工程 `datasets/` | `data/capture/` |
| 手套工程 `动捕数据/` | `data/mocap/` |
| dex `data/` | `data/retargeting/` |
| dex MANO 模型与动作样例 | `resources/mano/MANO_RIGHT.npz`、`data/mano/interhand_sample.npz` 及原 JSON |
| dex 与手套历史生成结果 | `output/archive/dex/`、`output/archive/hdx/` |
| 原采集与 mimic 虚拟环境 | `../.venvs/capture/`、`../.venvs/mimic/` |
| 原 dex 与手套技术说明 | `docs/legacy/dex/`、`docs/legacy/hdx/` |
| dex 十篇论文 | 根 `reference/`，PDF 原文保留 |

业务实现归入 `modules/`：采集编排为 `common/capture.py`，接收器为 `glove/receiver.py`、`mocap/receiver.py`，离线读取和时间轴为 `common/recordings.py`、`common/timeline.py`，回放为 `visualization/replay.py`。fmdata 解析、滤波和浏览器分别位于 `mocap/fmdata.py`、`mocap/processing.py`、`visualization/fmdata.py`。

MANO 动作处理位于 `mano/motion.py`，重定向与 mimic 适配位于 `retargeting/`，轨迹读写位于 `common/trajectory_io.py`。共享渲染器位于 `visualization/mano_render.py`、`visualization/robot_render.py`，单手检测器位于 `common/single_hand_detector.py`。旧工程根目录不保留兼容包装；使用 `workflow/` 作为运行入口。

`config/runtime.json` 和 `modules/common/paths.py` 统一定位资源及各自环境，环境内解释器符号链接保持其虚拟环境语义。采集默认仍写入 `output/{glove,mocap,combined}/`，MANO 和重定向结果仍写入 `output/mano/`、`output/retargeting/`；历史归档不作为默认输出。

`resources/migration_manifest.json` 保存旧路径、新路径、大小和 SHA256 校验信息。已保存元数据可能包含旧资源路径，读取时通过该清单解析到新资源；不改写输入文件字节。历史数据、模型和论文按原内容保留。

删除前的旧源码及嵌套 Git 状态已保存为 `archives/legacy_sources_20261114.tar.gz`。`docs/legacy/` 是历史资料，其中路径和命令可能已经失效；当前运行方式以根文档及 `workflow/` 为准。

新发现的原有 Gaia 左手稀疏离线重定向代码也已保留在 `modules/retargeting/sparse_gaia.py`、`sparse_offline.py`、`glove_gaia.py`，对应界面为 `modules/visualization/gaia_retarget_ui.py`；左手URDF资源位于 `resources/robots/hands/gaia_hand_left/`。
