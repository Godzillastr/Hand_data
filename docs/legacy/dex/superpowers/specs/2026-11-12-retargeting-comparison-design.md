# Gaia retargeting 统一接口与尺寸标定对比设计

## 需求

用户希望处理 MANO 与 Gaia 尺寸不一致的问题，收集更多开源 retargeting 算法，以函数接口切换调用并查看效果。已有 InterHand 180 帧序列、MANO 模型、Gaia Position 求解及 SAPIEN 动态视频管线。

调研结果见 `docs/retargeting_methods.md`。本文件是待确认的设计，尚未修改求解或渲染代码。

## 三种实现范围

1. **推荐首版：复用三个现有求解器，独立比较尺寸策略。** Position、Vector、DexPilot 均有 Gaia 配置。交付统一函数、单方法视频、组合视频和数值报告，不引入新训练环境。
2. **直接迁移外部 benchmark。** 借用 mimic_retargeter_lab 的更多方法，但需要 Gaia MJCF、landmark 和耦合映射，以及 MuJoCo/JAX 环境适配；验证范围更大。
3. **加入学习/物理方法。** GeoRT 需要 Gaia 配置和训练权重；SPIDER 需要更多物理场景配置。这些可以使用同一接口扩展，但首版不声称已经可用。

## 首版函数接口

新增 `example/retargeting/` 包：

```python
from example.retargeting import (
    available_methods,
    create_retargeter,
    retarget_sequence,
)

print(available_methods())  # 仅返回已在 Gaia 验证的后端

retarget = create_retargeter(
    method="dexpilot",             # position / vector / dexpilot
    robot="gaia",
    calibration=calibration,       # 参考姿态标定的不可变参数
    smooth=0.15,
)
qpos = retarget(joints_21x3)        # 返回完整 Gaia 关节角，单位 rad
result = retarget_sequence(joints_Nx21x3, method="vector",
                          calibration=calibration, fps=30, smooth=0.15)
```

- 单帧输入已经是米制、Gaia 方向、手腕局部的 21 点；MANO 转换只在前端执行一次。
- `create_retargeter` 返回有独立内部状态的可调用对象，以保存 warm start、滤波和 DexPilot 投影状态，提供 `reset()` 与 `joint_names`。
- 每次比较创建全新的求解器，不能让不同方法或不同序列共享状态。
- `retarget_sequence` 返回兼容现有轨迹格式的 `data`、`human_data`、metadata，并包含求解耗时及尺寸标定信息。
- 未知方法、无效输入、未标定尺寸策略提前报错；求解失败必须可见，不能静默登记为成功帧。

## 尺寸标定接口

```python
from example.retargeting import calibrate_size

calibration = calibrate_size(
    human_reference=flat_mano_joints_21x3,
    robot="gaia",
    mode="per_finger",            # manual / auto_global / per_finger
    scale=1.4,                    # 仅 manual 模式使用
    landmarks=landmark_config,
)
```

- 使用同一 MANO 手型参数生成平展参考姿态，机器人参考使用 URDF 的有效参考姿态及 mimic 关系。
- `manual` 使用固定比例，保留原有 `1.4` 基线。
- `auto_global` 以参考姿态的特征长度比例估计一个全局比例；在序列内固定。
- `per_finger` 分别计算五个固定比例，以对应指根为锚点映射末端位置；掌部锚点独立转换。
- 不逐帧重新计算比例，不从只有弯曲动作的序列最大距离推测平展骨长。
- 记录参考姿态、关节顺序、各指比例、锚点、单位与 link/offset。
- 当前末端 link 原点不等同于实际接触点。提供明确的 landmark 配置与可视化检查；未知 offset 使用零并标记为 link 原点比较，不猜测网格极值作为真实指尖。
- 统一由标定层负责长度变换；Vector 和 DexPilot 的内部 `scaling_factor` 在此入口覆盖为 `1.0`，避免重复缩放。
- Position 的 `target_link_names`、Vector 的 origin/task 以及 DexPilot 的指间向量都由同一组目标 landmark 解释。非零 offset 的接入要把位置与雅可比一起转换；未验证前不启用该选项。

## 对比与可视化

1. 从现有 InterHand 样例生成一次 MANO 几何和关节点，缓存供所有方法使用。
2. 所有方法共享相同输入帧、landmark、尺寸标定、平滑系数和帧率。每个实验记录上游方法来源及具体配置。
3. 输出 Position、Vector、DexPilot 三份轨迹与 MP4；另生成一份 MANO + 三种 Gaia 的组合视频。
4. 尺寸策略另做对照实验：同一算法依次使用 manual、auto_global、per_finger。明确标注这是缩放策略对比。
5. 输出每指位置/方向误差、指间距离变化、独立关节速度与加速度、限位比例、每帧求解时间。不同目标的算法不按一个误差指标简单宣布优胜。

预计入口：

```bash
python example/offline/compare_mano_retargeting.py \
  --methods position vector dexpilot \
  --size-mode per_finger
```

现有 `retarget_mano_sequence.py` 继续可用，并增加可选 `--method`；默认仍为 Position，保留原默认缩放行为。

## 文件职责

- `example/retargeting/__init__.py`：公开工厂、标定和批量接口。
- `example/retargeting/calibration.py`：参考姿态尺寸参数和目标位置变换。
- `example/retargeting/backends.py`：三个求解器适配、状态和关节顺序。
- `example/retargeting/evaluation.py`：统一 FK 指标及耗时结果。
- `example/offline/compare_mano_retargeting.py`：比较实验编排。
- 现有 `example/common/mano_motion.py`：拆出 MANO 几何生成，以便一次计算、多算法复用。
- 现有 SAPIEN 渲染器：增加可配置标签和多结果布局，保留已有单结果接口。
- `tests/retargeting/`：真实数值后端、标定、状态隔离、单位和输出顺序测试。
- `docs/retargeting_methods.md`：真实上游来源、方法状态及外部接入要求。

## 验收

- 对同一参考手型等比例放大人手输入时，自动标定模式下的机器人输出保持近似一致。
- 逐指标定不会把动态弯指距离变化抵消掉；每指系数在序列内恒定。
- 三种实际后端均能处理真实 InterHand 序列，输出有限且满足独立关节限位与 mimic 关系。
- 相同方法新建或 reset 后，对相同序列可重复；不同方法之间无状态污染。
- 不修改现有 YAML 比例、不覆盖用户原始数据，全部输出写入 `output/retargeting_comparison/`。
- 数值模式无需 GPU；可视化使用本机 GPU，并校验可解码视频帧数和 FPS。
- 完成后交付可直接运行的函数示例、比较命令、视频和指标报告。

## 自检

首版可运行后端与外部调研项目已区分；缩放策略不冒充新算法；坐标、手别、单位、关节顺序、滤波状态和标定参考均已明确。非零实际指尖 offset 的标定尚无测量数据，因此默认以 link 原点为统一比较目标，不把该值报告为物理接触精度。
