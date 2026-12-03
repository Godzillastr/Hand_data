# Gaia 接入 mimic_retargeter_lab

已实现并在 Gaia 右手上验证的外部后端：`joint_angle`、`hybrid`、`ako`、`keyvector`、`dexpilot`。它们调用官方实现，Gaia 适配层负责模型、配置、输入校验、平滑、限位及输出格式。

官方源码固定为 [4bf36ddc3516c3bdf651f857ce39db87673af585](https://github.com/mimicrobotics/mimic_retargeter_lab/tree/4bf36ddc3516c3bdf651f857ce39db87673af585)。外部 `dexpilot` 与本仓库原有 DexPilot 后端分开调用，不能据名称相同认定实现和参数相同。

## 在本机直接运行

在仓库根目录，使用原来能运行 MANO/SAPIEN 的环境：

```bash
conda activate dex_retarget
python example/offline/compare_mimic_gaia.py --methods joint_angle hybrid ako
```

默认读取已有 `output/mano_demo/interhand_sample.npz` 和 `output/mano_demo/MANO_RIGHT.npz`。每种方法生成一份完整轨迹和一段 MANO/Gaia 动态视频：

```text
output/mimic_gaia/
  joint_angle.pkl / joint_angle.mp4
  hybrid.pkl      / hybrid.mp4
  ako.pkl         / ako.mp4
  summary.csv / summary.json
  human_keypoints.npz / mano_geometry.npz
  model/right_hand.xml
```

只计算、不渲染：

```bash
python example/offline/compare_mimic_gaia.py \
  --methods joint_angle hybrid ako keyvector dexpilot --no-render
```

单个算法、预览、修改尺寸比例和平滑：

```bash
python example/offline/compare_mimic_gaia.py \
  --methods ako --scale 1.4 --smooth 0.15 --show
```

`--max-frames 30` 可缩短验证。`--strict` 在优化器报告失败时立即停止；默认保留有限且符合关节约束的输出，并在报告中明确记录失败状态。

## 新机器准备外部环境

上游要求 Python 3.12；现有 MANO/SAPIEN 环境继续保留。以下命令创建项目内的 `output/mimic_env`，下载指定版本源码到 `output/dependencies/mimic_retargeter_lab`，安装所需 CPU 依赖：

```bash
python example/offline/setup_mimic_gaia.py --python /path/to/python3.12
```

本机可用的命令为：

```bash
python example/offline/setup_mimic_gaia.py \
  --python /home/dx/anaconda3/envs/frrobot_py312/bin/python
```

需要网络、Git 和已有 Python 3.12。重定向求解使用 CPU；视频导出使用现有 SAPIEN/GPU。首次运行数值优化时 JAX 会编译，耗时单独记录为 `first_call_ms`。

MANO 模型和示例动作的准备见 [MANO 工作流](mano_gaia_workflow.md)。安装脚本不分发 MANO 模型，也不修改已有 Conda 环境。

## 函数接口

以下代码在 `output/mimic_env/bin/python` 中运行。输入为**米制、手腕局部坐标、Gaia 方向**的标准 21 点；与当前 `gaia_motion.pkl` 中的 `human_data` 一致。原始 MANO 坐标需先通过现有前端转换为 `(-y, z, -x)`。

```python
from example.common.trajectory_io import load_trajectory
from example.retargeting.mimic_backend import (
    available_methods, create_retargeter, retarget_sequence,
)

points = load_trajectory("output/mano_demo/gaia_motion.pkl")["human_data"]
print(available_methods())

retarget = create_retargeter("hybrid", scale=1.4, smooth=0.15)
qpos = retarget(points[0])       # (20,), rad；包括四个联动关节
print(retarget.joint_names)     # 按名称对接其他机器人库，勿假定顺序相同
print(retarget.last_info)       # 耗时、优化器状态、裁剪数
retarget.reset()                # 开始新的独立动作序列前重置

result = retarget_sequence(points, method="ako", fps=30, scale=1.4)
# result: human_data、data、meta_data，可用 save_trajectory 保存
```

每个实例持有自己的优化器和平滑状态。若需要同时处理多个序列，应为每个序列创建独立实例。

已有关键点轨迹可跳过 MANO 模型计算，直接运行：

```bash
PYTHONNOUSERSITE=1 output/mimic_env/bin/python \
  example/offline/retarget_mimic_gaia.py \
  --input-path output/mano_demo/gaia_motion.pkl \
  --methods joint_angle hybrid ako --output-dir output/mimic_gaia
```

该入口也接受包含 `human_data: (N,21,3)`、`fps` 的 NPZ。输入必须已经完成坐标和单位转换；读取 pickle 时仅使用可信本地文件。

## Gaia 配置与方法差异

配置位于 `example/retargeting/configs/mimic_gaia/`。

| 方法 | 本次调用的上游实现 | Gaia 适配内容 |
| --- | --- | --- |
| Joint Angle | `JointAngleRetargeter` | 通过上游人手 IK 提取角度，按显式映射控制 16 个独立关节。四个从动关节同时映射，避免伪逆平均导致角度减半。 |
| Hybrid | `HybridRetargeter` | Joint Angle 每帧提供初值，再以 Keyvector 优化。 |
| AKO | `AKORetargeter` | 使用上游 wrist、pinch、orientation 目标及正则化。 |
| Keyvector | `KeyvectorRetargeter` | 优化手腕到指端等配置向量。 |
| DexPilot | `DexPilotRetargeter` | 使用该框架自己的捏合目标切换和优化。 |

几何方法固定使用 `--scale` 指定的长度比例，并保留上游 Kabsch 对齐，但 Gaia 掌部对齐点改为手腕、食指根和小指根。拇指根部的几何差异不再用于旋转整个目标手；不会逐帧根据弯指后的腕尖长度重新估计比例。Joint Angle 不使用长度缩放。

Gaia 配置将优化上限设为 100 次。原模板的 20 次不足以让本样例的 Hybrid 等方法稳定收敛。保留上游目标函数和求解器；本次修改的是目标手配置。

当前关键点定义为 `right_*_link_1` 的指根、`link_4` 原点的末节基点，以及附着在 `link_4` 上的末端 site。末端偏移位于 `example/retargeting/configs/gaia_landmarks.yaml`，取自原 STL 网格局部 +X 末端 2 mm 区域的唯一顶点均值，取整到 0.1 mm，仅是几何代理点，并非实测接触点。实测后应替换这些偏移。轨迹 metadata 的 `tip_offsets_m` 会记录本次实际使用的偏移。

旧配置把 `link_4` 原点当作指尖，导致 JOINT4 转动不改变目标点位置，独立的拇指 JOINT4 无法被指尖损失驱动；旧 AKO 样例中它一直保持约 8.59°。现在末端 site 随末节旋转，位置及末节方向目标可以约束它。这次修正的是几何优化后端；Joint Angle 的角度轴和零位映射仍属于基线，需单独标定。

## 运动不像时，先检查什么

用户提供的限位与当前 URDF 的最大差异约 0.002°，来自弧度小数取舍。限位定义可达范围，不能单独保证动作相似。本次已修正上述末端目标点和掌部对齐配置；没有通过放宽机械限位追求视觉相似。

真机 `positions` 顺序为拇指 4 项、食指/中指/无名指/小指各 3 项，共 16 项。视频轨迹有 20 项，包含四个被动关节；应按 `joint_names` 提取独立关节，不能直接把 20 项发给真机，或假定另一库的前 16 项就是该顺序。本项目数值角度单位是 rad；用户表格为 degree。四个被动关节的关系目前沿用 URDF 中的 `JOINT4 = JOINT3`，该关系应在真机上另行核对。

保留旧结果的同时重跑修正版：

```bash
conda activate dex_retarget
python example/offline/compare_mimic_gaia.py \
  --methods ako hybrid keyvector dexpilot \
  --output-dir output/mimic_gaia_corrected --strict
```

本次检查还生成了 `output/mimic_gaia_corrected/ako_before_after.mp4`（旧 Gaia / 修正 Gaia / MANO），以及 `landmark_diagnostics.json`。后者使用共同的掌部对齐、相同固定比例、相同几何代理指尖评估两份轨迹；代理点误差不能当作实测接触精度，也不能据单段动作宣布某方法普遍最优。

同一 180 帧样例中的 AKO：共同参考下的腕部相对指尖 RMSE 从 65.40 mm 降到 35.88 mm，末节方向平均误差从 27.64° 降到 14.30°，拇指 JOINT4 从固定约 8.59° 改为约 19.87°～64.61°。原始和修正视频均保留。修正后仍有可见差异，不能把数值改善等同于完整姿态匹配。

如果仍有明显差异，下一步应分别标定关节正负方向、零位、实际末端位置，以及同一平展姿态下的逐指尺寸比例。Gaia 四指存在被动联动，人手的 PIP/DIP 可独立变化，完整关节姿态通常不能逐项一致，需要明确优先保留指尖、末节方向还是捏合关系。

MJCF 从 Gaia 原 URDF 的变换、轴、限位和网格生成，具有 20 个全关节、16 个独立控制和四条联动等式。部分 URDF 连杆惯量为零，转换器只在生成的运动学模型中补正惯量，未修改源 URDF；不将这个模型当作经过验证的动力学模型。

`sampling_based` 和 `geort` 本次未登记为可用。前者还需 GPU 采样配置与验证，后者需 Gaia 专用训练权重。

## 输出如何判断

轨迹 metadata 保存上游版本、完整配置、关节名、源帧号、每帧耗时、SLSQP 状态和角度裁剪数。`summary.csv` 汇总首帧编译/计算耗时、后续帧耗时分位数以及失败数量；它不是动作质量评分。

Joint Angle 的原始映射可能超出机械限位，适配层会裁剪并计数。优化器“成功”只表示其数值终止条件满足，并不保证姿态、捏合或任务效果最佳。尺寸与关键点尚需进一步标定。

## 验证

外部运行环境中：

```bash
PYTHONNOUSERSITE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 \
  output/mimic_env/bin/python -m pytest tests/retargeting -q
```

若环境没有 pytest，可先执行 `output/mimic_env/bin/python -m pip install pytest`。模型测试用独立 Pinocchio 基准核对三组姿态下 20 个连杆的位姿；算法测试直接调用真实上游后端，检查变化、限位、联动、重置和收敛状态。

MANO 前端与跨环境调用回归：

```bash
MANO_MODEL_PATH="$PWD/output/mano_demo/MANO_RIGHT.npz" \
  PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest \
  tests/offline/test_mano_motion.py tests/offline/test_mimic_compare.py -q
```

上游根 LICENSE、`LICENSE_THIRD_PARTY.md` 与版本标记随本地依赖保存。上游根许可证为 MIT，但包 metadata 和第三方说明还列有 CC BY-NC 4.0 组件；本接入不下载 GeoRT 权重，也不替上游改写其授权条款。
