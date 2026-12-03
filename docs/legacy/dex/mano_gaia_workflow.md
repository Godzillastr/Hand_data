# MANO → GaiaHand：动态视频与静态演示

程序用开源 [smplx](https://github.com/vchoutas/smplx) 的 MANO 前向计算生成人手网格，经仓库已有的 **Position** 优化器求解 GaiaHand 关节角，再用 SAPIEN 并排显示两只手。动态入口读取真实动作序列，静态入口展示单个 mean/flat 姿态；均无需摄像头或训练。

## 动态演示：本机直接导出 MP4

已准备好 [InterHand2.6M 官方](https://mks0601.github.io/InterHand2.6M/) 30 FPS 标注中的一段真实右手动作：

- 序列：`ROM07_RT_Finger_Occlusions`，capture `0`。
- 原始帧号：`22360–22539`，连续 180 帧，时长 **6 秒**。
- 动作参数：`output/mano_demo/interhand_sample.npz`。
- 来源文件及下载片段 SHA-256：`output/mano_demo/interhand_sample.source.json`。
- 已生成视频：`output/mano_demo/mano_gaia_motion.mp4`。
- 视频开始、中间和结尾的预览：`output/mano_demo/mano_gaia_motion_preview.jpg`。
- 机器人轨迹：`output/mano_demo/gaia_motion.pkl`。

在仓库根目录重新导出：

```bash
/home/dx/anaconda3/envs/dex_retarget/bin/python \
  example/offline/retarget_mano_sequence.py
```

默认使用本机准备好的 MANO_RIGHT.npz 和动作样例。左侧蓝色是 GaiaHand，右侧肤色是逐帧变化的 MANO。**输出是包含两只手同步运动的 MP4**。轨迹保存每帧关节角及原始数据集帧号。

其他运行方式：

```bash
# 导出过程中打开预览窗口；q 关闭预览，视频导出继续完成。
python example/offline/retarget_mano_sequence.py --show

# 只计算轨迹，不需要 GPU/图形环境。
python example/offline/retarget_mano_sequence.py --no-render

# 使用自己的标准 MANO 序列。
python example/offline/retarget_mano_sequence.py \
  --input-path /path/to/motion.npz \
  --mano-model-path /path/to/MANO_RIGHT.npz \
  --max-frames 300 --smooth 0.15 --scale 1.4 \
  --output-path output/mano_demo/my_gaia.pkl \
  --output-video-path output/mano_demo/my_comparison.mp4
```

`--max-frames` 默认 180；更长输入需要相应增大。`--fps` 可覆盖输入帧率，改变播放速度。`--smooth` 在 `(0, 1]` 内，越小越平滑。MP4 导出完成后自动退出。

### 重新下载官方动作样例

```bash
python example/offline/download_interhand_sample.py
```

下载器只流式读取官方 test MANO 标注和序列元数据文件开头各 **8 MiB**，选择其中一段连续右手动作，保存为 NPZ。无需下载 RGB、深度图或完整标注。下载器不获取 MANO 模型文件。若以后官方调整了文件链接，需要更新下载器中的官方文件 ID；也可以按下面的方式使用本地标注。

### 使用原始 InterHand JSON

```bash
python example/offline/retarget_mano_sequence.py \
  --input-path /path/to/InterHand2.6M_test_MANO_NeuralAnnot.json \
  --interhand-data-path /path/to/InterHand2.6M_test_joint_3d.json \
  --capture-id 0 --sequence-name ROM07_RT_Finger_Occlusions \
  --start-frame 22360 --max-frames 180
```

`--interhand-data-path` 也可指定官方 `*_data.json`。元数据用于识别录制片段边界，避免把不同动作拼接起来。缺失右手拟合或缺帧会分割连续片段。未指定动作时选最长的可用连续右手片段；指定开始帧时，该帧必须存在有效右手拟合。

### 标准动作 NPZ 格式

| 字段 | 形状 | 约定 |
| --- | --- | --- |
| `poses` | `(N, 48)` | 根部 3 维 + 15 个手指关节轴角 45 维，单位弧度，非 PCA |
| `betas` | `(10,)` 或 `(N, 10)` | MANO 形状参数，默认零 |
| `fps` | 标量 | 正数，默认 30 |
| `flat_hand_mean` | 布尔标量 | 默认 false，表示姿态为模型均值的偏移；true 表示相对平展姿态 |
| `frame_indices` | `(N,)` | 可选，连续递增的原始帧号，用于保留来源信息 |

InterHand `pose` 是减去模型均值后的轴角，因此读取时固定使用 `flat_hand_mean=False`，不能当作 PCA 或平展姿态轴角。两只手的手腕在本演示中固定：源数据的全局旋转和平移不驱动底座，手指关节和形状参数逐帧生效。显示网格与求解目标一起转换到 Gaia 坐标轴。

## 静态演示：本机直接运行

```bash
cd /home/dx/文档/Hand_Motion/Hand_data/dex-retargeting
conda activate dex_retarget

python example/offline/demo_mano_gaia.py \
  --mano-model-path output/mano_demo/MANO_RIGHT.npz
```

左边蓝色为 GaiaHand，右边肤色为 MANO。按 `q` 或关闭窗口退出。

`output/mano_demo/MANO_RIGHT.npz` 已从本机 HaWoR 工程的 MANO_RIGHT.pkl 转换为纯数组格式，供本机运行使用；模型文件不会加入版本控制。当前环境已安装 `smplx==0.1.28`。

默认显示 MANO 模型自带的 **mean** 姿态，也可显示平展姿态：

```bash
python example/offline/demo_mano_gaia.py \
  --mano-model-path output/mano_demo/MANO_RIGHT.npz \
  --pose flat
```

`--scale` 默认 `1.4`，用于调节人手指尖相对手腕的位置尺度。人手和 Gaia 的形态、关节结构不同，Position 求解的结果是近似匹配。

## 导出结果

只计算和保存关节角，无需图形环境：

```bash
python example/offline/demo_mano_gaia.py \
  --mano-model-path output/mano_demo/MANO_RIGHT.npz \
  --no-viewer
```

同时离屏保存对比图：

```bash
python example/offline/demo_mano_gaia.py \
  --mano-model-path output/mano_demo/MANO_RIGHT.npz \
  --no-viewer --output-image output/mano_demo/mano_gaia.png
```

- 轨迹默认保存为 `output/mano_demo/gaia_pose.pkl`；`--output-path` 可以更改路径。
- 轨迹复用现有格式：`human_data` 为 `(1, 21, 3)` 米制关节点，`data` 为 `(1, 20)` 弧度制 Gaia 完整关节角，metadata 记录关节名和配置。
- 20 个机器人关节中包含 4 个 mimic 关节，优化变量为 16 个。
- 关节点和显示网格一起从 MANO 坐标转换到 Gaia 坐标：`(x, y, z) → (-y, z, -x)`，并以 MANO 手腕为原点。
- 所有绘图模式均需要可用的 Vulkan 驱动；`--no-viewer` 不带 `--output-image` 时完全不初始化 SAPIEN。
- 本机已验证的截图为 `output/mano_demo/mano_gaia.png`。

## 换机器或使用其他模型文件

在已安装项目示例依赖的环境中额外安装：

```bash
python -m pip install smplx==0.1.28 torch
```

提供自己的右手模型路径：`--mano-model-path /path/to/MANO_RIGHT.npz`。这里的 NPZ 是 **MANO 模型参数**，不是姿态序列。模型文件需按 [MANO 官方网站](https://mano.is.tue.mpg.de/) 的说明单独获取。

也可以直接传 `.pkl`，但旧 MANO 文件可能依赖 chumpy，而 chumpy 与新版 Python/NumPy 存在兼容问题。可以在能正常加载旧模型的环境中转换一次，再用 NPZ 运行本演示：

```python
import pickle
import numpy as np

with open("MANO_RIGHT.pkl", "rb") as stream:
    model = pickle.load(stream, encoding="latin1")
arrays = {}
for name, value in model.items():
    if hasattr(value, "r"):
        value = value.r
    if hasattr(value, "toarray"):
        value = value.toarray()
    arrays[name] = np.asarray(value)
np.savez("MANO_RIGHT.npz", **arrays)
```

## 验证

```bash
MANO_MODEL_PATH="$PWD/output/mano_demo/MANO_RIGHT.npz" \
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
python -m pytest tests/offline/test_demo_mano_gaia.py -q
```

`MANO_MODEL_PATH` 指向本机模型时会运行真实 MANO/Gaia 集成测试；未设置时只跳过该集成测试。关闭 pytest 插件自动加载可避免本机 ROS 测试插件的额外依赖影响这个独立示例。

动态数据与 CLI 测试：

```bash
MANO_MODEL_PATH="$PWD/output/mano_demo/MANO_RIGHT.npz" \
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest \
  tests/offline/test_mano_motion.py \
  tests/offline/test_mano_motion_cli.py \
  tests/offline/test_download_interhand_sample.py -q
```

GPU 视频集成测试另需设置 `MANO_RENDER_TEST=1` 和 `MANO_SEQUENCE_PATH`，运行 `tests/rendering/test_render_mano_motion.py`；它会检查输出帧率、帧数，以及排除文字区域后两只手的画面都发生变化。
