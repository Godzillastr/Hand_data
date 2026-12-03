# 视频检测与离线重定向

本文是本工程离线视频流程的推荐入口。所有命令均从**仓库根目录**运行。

## 1. 先认识这条流程

```text
输入视频
  ├─ detect_and_visualize_from_video.py → 机器人轨迹 + 人手/机器人骨架调试视频
  └─ detect_human_from_video.py → 人手关键点轨迹 + 人手骨架视频
                                  ↓
                          retarget_from_pickle.py
                                  ↓
                             机器人轨迹
                                  ↓
              render_robot_hand.py / render_robot_hand_with_human.py
                                  ↓
                        SAPIEN 窗口或机械手视频
```

调试检测质量时用第一条；比较机器人、算法或缩放参数时，推荐第二条：**只检测一次，反复重定向**。

| 文件 | 职责 |
| --- | --- |
| `example/common/single_hand_detector.py` | MediaPipe 检测与人手局部坐标变换 |
| `example/common/video_pipeline.py` | 共用检测循环、机器人配置构建、参考量构造、离线重定向 |
| `example/common/trajectory_io.py` | pickle 兼容读取、数据校验、帧率与播放时间线 |
| `example/video/detect_and_visualize_from_video.py` | 检测 + 重定向 + 骨架调试绘制 |
| `example/video/detect_human_from_video.py` | 只检测，生成可复用的人手关键点 |
| `example/offline/retarget_from_pickle.py` | 已保存的人手关键点 → 机器人关节角 |
| `example/rendering/render_robot_hand.py` | 机器人轨迹 → SAPIEN 渲染 |
| `example/rendering/render_robot_hand_with_human.py` | 同时渲染机器人与对应的人手骨架 |
| `src/dex_retargeting/` | 核心优化算法、配置、运动学、滤波与 mimic 关节补全 |

`example/offline/detect_from_video.py` 只输出轨迹；旧 profiling 人手检测入口迁入 `example/video/generate_human_data_from_video.py`，旧调试包装归入 `example/legacy/`。Gaia/OmniHand 的真实机械手控制和推拿实验脚本仍有各自入口。

## 2. 环境

本机已验证的环境：

```bash
conda activate dex_retarget
python --version
# Python 3.10
```

也可直接使用 `/home/dx/anaconda3/envs/dex_retarget/bin/python`。仓库内 `.conda/` 当前不是可运行本工程的环境。

重新安装时，核心库还需要 Torch；示例额外依赖 OpenCV、MediaPipe、tyro，渲染额外依赖 SAPIEN。以当前工程的 `pyproject.toml` 为准：

```bash
python -m pip install torch --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e '.[example,dev]'
```

机器人模型目前使用 `assets/robots/hands/`；不要混用 `assets/hands/` 和 `assets/dex-urdf/robots/hands/` 下的其他副本。Gaia 配置目前只有右手；OmniHand 有左右手配置。

## 3. 快速开始：视频直接生成机器人轨迹

```bash
python example/video/detect_and_visualize_from_video.py \
  --video-path data/videos/human_hand_video.mp4 \
  --robot-name gaia \
  --retargeting-type vector \
  --hand-type right \
  --output-path output/gaia_vector.pkl \
  --output-video-path output/gaia_vector_debug.mp4
```

机器人名称用 `gaia`、`omnihand`、`allegro` 等核心枚举值。`gaiahand_right` 是旧实验命名，不能用在这些 CLI 中。

输出调试视频上，人手骨架来自 MediaPipe 的 2D 像素点，机械手骨架由机器人正运动学生成。机械手显示在旁边，使用尺度匹配的平面投影；它没有相机标定含义。

常用参数：

- `--max-frames 30`：只处理前 30 个源帧，便于快速检查。
- `--selfie`：镜像/自拍视角的左右手判定；没有检测到手时检查此项和 `--hand-type`。
- `--output-video-path None`：只生成轨迹。
- `--position-scale 1.4`：position 模式的人手位置缩放；vector/dexpilot 仍使用 YAML 中的缩放。

保留的无调试视频旧入口：

```bash
python example/offline/detect_from_video.py \
  --video-path data/videos/human_hand_video.mp4 \
  --robot-name omnihand --retargeting-type vector --hand-type right \
  --output-path output/omnihand_vector.pkl
```

## 4. 推荐实验方式：检测一次，重复重定向

先检测并保存人手：

```bash
python example/video/detect_human_from_video.py \
  --video-path data/videos/human_hand_video.mp4 \
  --hand-type right \
  --output-path output/human.pkl \
  --output-visual-video-path output/human_debug.mp4
```

然后从相同关键点生成 Gaia vector 轨迹：

```bash
python example/offline/retarget_from_pickle.py \
  --human-joint-path output/human.pkl \
  --robot-name gaia --retargeting-type vector \
  --output-path output/gaia_vector.pkl
```

再生成 OmniHand position 轨迹，无须重新检测：

```bash
python example/offline/retarget_from_pickle.py \
  --human-joint-path output/human.pkl \
  --robot-name omnihand --retargeting-type position \
  --position-scale 1.4 \
  --output-path output/omnihand_position.pkl
```

新文件会记录左右手，离线重定向默认沿用；显式指定相反的 `--hand-type` 会报错。旧数组没有左右手信息，默认右手；左手旧数据需显式指定 `--hand-type left`。

position 的参考量是 `wrist + position_scale * (target_points - wrist)`。默认 1.4 继承原 `detect_from_video.py` 的调试设置；如需原始尺度，用 `--position-scale 1.0`。这和渲染器的模型显示比例、vector 配置的 `scaling_factor` 是不同参数。

## 5. 渲染机器人轨迹

只渲染机器人：

```bash
python example/rendering/render_robot_hand.py \
  --pickle-path output/gaia_vector.pkl \
  --output-video-path output/gaia_vector.mp4 --headless
```

同时渲染对应人手骨架：

```bash
python example/rendering/render_robot_hand_with_human.py \
  --pickle-path output/gaia_vector.pkl \
  --output-video-path output/gaia_with_human.mp4 --headless
```

不加 `--headless` 可打开 SAPIEN 窗口。headless 仍需要可用的图形驱动和 SAPIEN 渲染设备，它不等同于 CPU 软件渲染。

机器人关节通过名称映射到 SAPIEN 的关节顺序。OmniHand 的主动/被动关节补全继续由现有 mimic 适配器处理。

## 6. 数据格式与输出规则

新文件统一为 pickle 字典：

```python
{
    "human_data": ...,  # (N, 21, 3)，米，腕部局部 MANO 朝向坐标
    "human_joint": ..., # 同一数组的兼容别名
    "data": ...,        # 可选，(N, dof)，完整机器人关节角
    "meta_data": {
        "schema_version": 1,
        "fps": 30.0,
        "frame_indices": ...,     # N 个有效样本对应的源帧号，从 0 开始
        "source_frame_count": ...,# 处理过的源视频帧数，包含漏检帧
        "hand_type": "right",
        "source_video": "...",
        # 机器人轨迹另含 config_path、joint_names、dof、retargeting_type、position_scale
    },
}
```

人手坐标是局部骨架，不包含相机世界坐标下的完整手腕运动。以手腕跟随为目标的推拿实验有额外处理，不能直接把这里的数据当作世界坐标轨迹。

检测失败的帧不会产生伪造的关键点或 qpos。调试视频保留所有源帧；渲染机器人时按 `frame_indices` 保持上一个有效姿态，首个有效姿态之前使用第一个姿态，因此新文件的输出时长与处理过的源视频一致。旧文件没有这些信息时，按连续样本、30 FPS 播放，无法恢复原视频漏检的时间。

统一读取器兼容：旧原始人手列表/数组、旧 `human_joint`、旧 `human_data`、只有 `data + meta_data` 的机器人轨迹。只有机器人数据的旧文件能单独渲染机器人，不能凭空恢复人手骨架。手和机器人样本数不一致时明确报错。

显式输出路径始终生效：`output/a.pkl` 相对当前工作目录，`/tmp/a.pkl` 保持绝对路径。省略输出参数时，检测脚本统一写入根目录 `output/video/`；分析脚本写入 `output/analysis/`。新实验建议显式写到根目录 `output/`。这些生成目录已忽略，历史文件位置详见[迁移清单](file_layout_migration.md)。

pickle 输出不能覆盖输入视频/关键点文件；渲染输出不能覆盖输入 pickle 或元数据记录的源视频。

## 7. 验证与排查

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest \
  tests/offline/test_offline_video_pipeline.py \
  tests/offline/test_detect_and_visualize_script.py \
  tests/offline/test_profiling_render_cli.py \
  tests/rendering/test_render_robot_hand_with_human.py -q
```

本机 ROS 会自动注册额外 pytest 插件，临时设置 `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` 可隔离这些插件。原 profiling 文档引用的 `render_robot_hand_myrobot_position.py` / `render_robot_hand_myrobot_vector.py` 在当前仓库不存在；请使用本页的 `retarget_from_pickle.py` 加现有渲染器。

没有检测结果时检查视频、左右手和 `--selfie`；输出视频打不开时检查路径、编码器和图形环境。机器人配置不存在时，报错会给出缺失 YAML 的完整路径。

### 本次整理的验证记录

- 非 optimizer 回归测试：104 passed、1 skipped；跳过项是引用已缺失旧实验文件的 `tests/legacy/test_gaiahand_vector_script.py`。未运行 `tests/core/test_optimizer.py` 的完整优化器矩阵。
- 改动的 Python 文件通过 Ruff 检查与格式检查。
- 仓库样例视频前 12 帧已用实际 MediaPipe 检测，并生成 Gaia vector `(12, 20)`、OmniHand position `(12, 16)` 轨迹；profiling 旧入口也生成了 12 帧、30 FPS 的 Gaia position 骨架调试视频。
- 已读取并验证仓库中的五份新旧实际 pickle，覆盖原始人手数组、纯机器人轨迹、人手与机器人联合轨迹。
- SAPIEN 实际渲染在 `sapien.Scene()` 创建阶段报 `vk::PhysicalDevice::createDeviceUnique: ErrorExtensionNotPresent`，当前环境未生成机械手渲染 MP4。轨迹读取、关节映射前的数据校验及播放时间线有自动化覆盖；图形渲染仍需在可用 Vulkan 设备上复核。
- 第一轮实际检查输出位于 `/tmp/dex-offline-smoke/`。目录迁移后又用新入口完成 6 帧 Gaia 检测/调试视频、OmniHand position 重定向，以及用旧输入路径导出 297 帧拇指轨迹，输出位于 `/tmp/dex-layout-smoke/`。原输入文件按迁移清单移动，内容哈希保持不变。
