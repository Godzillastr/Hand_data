# 人手到 GaiaHand：开源 retargeting 方法调研

调研日期：2026-11-12；接入更新：2026-11-13。mimic_retargeter_lab 的 Joint Angle、Hybrid、AKO、Keyvector 和 DexPilot 已新增 Gaia 适配与函数接口，见 [运行说明](gaia_mimic_workflow.md)。其余外部项目仍是调研条目，未因列入清单而自动成为可运行后端。

## 尺寸差异如何处理

尺寸处理包括单位、坐标、掌部几何、各指骨长和目标点定义。全局比例只能解决近似等比例放大，不能单独解决拇指比例和掌宽差异。

1. **统一单位和坐标。** 输入为米制、手腕局部坐标。现有 MANO 转 Gaia 的旋转为 `(-y, z, -x)`。
2. **统一目标点。** 原生 Gaia YAML 使用 `right_*_link_4` 的坐标原点。STL 网格在这些原点外仍有延伸，不能直接称为实际指尖。mimic 适配层现使用附着在末节上的网格末端代理 site，并将 `link_4` 原点作为末节基点；详见 `example/retargeting/configs/gaia_landmarks.yaml`。这些 offset 尚未经过接触点实测标定，指标应明确区分连杆原点、网格代理点和实测接触点。
3. **固定的整体比例。** 在参考平展姿态中估计机器人/人手的特征长度比例，用于整段序列。不要逐帧按当前手腕到指尖距离计算比例，否则弯指造成的距离变短会被错误抵消。
4. **逐指标定。** 在相同参考姿态中，分别估计五个手指的长度比例，并以各自 MCP/指根为锚点映射到机器人对应指根。掌部锚点和骨长分开处理。
5. **骨段方向或关节角。** 单位骨段方向和相邻骨段夹角不随整体尺寸变化，但仍需处理掌宽、拇指轴、联动和关节限位。
6. **捏合关系。** 按指根缩放可能改变两指间距离；需要单独查看捏合，或用 DexPilot 一类显式处理指间关系的方法。

普通 Vector 方法通常仍匹配有长度的向量，不天然消除尺寸影响。只有方向归一化、骨长重建或显式标定才解决相应的长度差异。

## 已核对的开源实现

| 方法/框架 | 来源 | 思路与接入条件 |
| --- | --- | --- |
| Position | [dex-retargeting](https://github.com/dexsuite/dex-retargeting) | 笛卡尔目标位置优化。本仓库已有 Gaia 配置，可优先封装。 |
| Vector | [dex-retargeting](https://github.com/dexsuite/dex-retargeting) | 匹配指定 link 间向量。本仓库已有 Gaia 配置；需要统一缩放。 |
| DexPilot | [dex-retargeting](https://github.com/dexsuite/dex-retargeting)、[原论文项目](https://sites.google.com/view/dex-pilot) | 结合指间关系和投影。本仓库实现是参考该方法的 Huber 变体，应保留这一说明。 |
| Joint Angle | [mimic_retargeter_lab](https://github.com/mimicrobotics/mimic_retargeter_lab) | 已接入 Gaia：显式角度映射、20/16 关节联动和限位。 |
| Keyvector | [mimic_retargeter_lab](https://github.com/mimicrobotics/mimic_retargeter_lab) | 已接入 Gaia；与 Vector 属于相近方法族，不重复计为全新算法。 |
| Hybrid | [mimic_retargeter_lab](https://github.com/mimicrobotics/mimic_retargeter_lab)、[mimic-one](https://arxiv.org/abs/2506.11916) | 已接入 Gaia：上游 Joint Angle 初值 + Keyvector 优化。 |
| AKO | [mimic_retargeter_lab](https://github.com/mimicrobotics/mimic_retargeter_lab)、[论文](https://arxiv.org/abs/2506.09384) | 已接入 Gaia：使用上游目标与求解器、Gaia 关节和 landmark 配置。 |
| SBR / Smooth Operator | [mimic_retargeter_lab](https://github.com/mimicrobotics/mimic_retargeter_lab)、[论文](https://arxiv.org/abs/2607.07491) | 无梯度采样优化。其实现使用 GPU 并行，需要另建 Gaia 模型/耦合配置。 |
| GeoRT | [官方代码](https://github.com/facebookresearch/GeoRT) | 神经映射；自定义手需要机器人配置和相应训练权重。现有 Allegro 权重不能直接当 Gaia 权重。 |
| MANO embodiment mapping | [DFKI hand_embodiment](https://github.com/dfki-ric/hand_embodiment) | 用 MANO 状态中间表示映射到不同机械手；已有目标手不含 Gaia，需要新增映射配置。 |
| SPIDER | [官方代码](https://github.com/facebookresearch/spider) | 物理重定向框架。适合后续手物操作，需要更多模型、对象和模拟配置；当前无物体的简单手势比较不优先接入。 |

其中 mimic_retargeter_lab 的 [新手型集成文档](https://github.com/mimicrobotics/mimic_retargeter_lab/blob/main/docs/integrating_new_hand.md) 要求手模型、landmark、独立关节到完整关节映射及逐方法配置；部分路径使用 MuJoCo/MJX，不能只改一个 `robot_name` 就复用 Gaia URDF。

上游授权参考：dex-retargeting 为 MIT；mimic 框架根 LICENSE 为 MIT，其 GeoRT 第三方组件有单独条款；GeoRT 官方为 CC BY-NC 4.0；DFKI 为 BSD-3-Clause。实际引入代码时应记录来源版本并保留对应许可，不把文档中的方法描述当作第三方源码。

## 首版建议

先封装本仓库可运行的 Position、Vector、DexPilot，并在同一个接口中提供手动比例、参考姿态自动全局比例、逐指比例。算法和尺寸策略是两个独立参数。更换缩放策略是实验配置，不宣称为新增的论文算法。

使用同一段 InterHand 动作、同一组 landmark、同一平滑参数比较结果。导出逐方法 MP4、MANO + 三种 Gaia 的组合视频、CSV/JSON 指标和标定参数。

2026-11-13 已按用户确认的外部算法范围，另建 `example.retargeting.mimic_backend` 接口接入 Joint Angle、Hybrid、AKO、Keyvector、外部 DexPilot。原先设想的三种尺寸策略和原生/外部后端全部统一的大比较框架仍未实现。SBR、GeoRT 等继续保留为待适配条目。

## 比较指标

- 对同一组已定义 link/offset 目标的位置误差，单位 mm；保留每指结果。
- 指尖方向误差，单位 degree，以及拇指与其余手指的间距变化。
- 独立关节的速度、加速度及限位触及比例。
- 每帧求解耗时，排除 MANO 前向计算、视频编码、冷启动。
- 有限数、URDF 关节限位和 mimic 约束校验。

不同方法优化目标不同，单一位置误差最小不等于整体手势或捏合最佳。各算法都必须显示相同的未缩放 MANO 作为视觉参照，并在输出中记录实际使用的缩放策略。
