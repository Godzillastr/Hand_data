# MANO 姿态序列到 GaiaHand 的运动重定向

> 范围更新（2026-11-12）：用户随后明确“简单演示就行了，不要求动作”。实际交付缩减为一个 MANO mean/flat 静态姿态到 Gaia 的 Position 映射与并排 SAPIEN 显示；不实现以下原提案中的序列、循环动作、Vector/DexPilot 切换。最终运行方式见 `docs/mano_gaia_workflow.md`，实施记录见 `docs/superpowers/plans/2026-11-12-mano-gaia-demo.md`。以下保留原始提案供追溯。

## 目标

新增一个离线入口，把 MANO 右手姿态序列转换为 GaiaHand 关节角序列，并支持 SAPIEN 同步回放 MANO 人手和 GaiaHand。用户没有现成的 MANO 序列，因此首版必须包含可生成的张手、弯指、再张手演示；演示确实经过 MANO 前向计算，不能用 MediaPipe 数据替代。

## 已检查的项目条件

- `example/retargeting_position/mano_layer.py` 有基于 manopth 的 MANO 包装，但当前 `dex_retarget` 环境没有 manopth 或 smplx。
- Gaia 右手 URDF 位于 `assets/robots/hands/gaia_hand/gaiahand20_right.urdf`。
- Position、Vector 和 DexPilot 配置均已存在；本功能复用它们，不改变已有配置。
- `example/common/trajectory_io.py` 已定义人手关节点、机器人关节角及时间信息的轨迹格式。
- 本机相邻工程存在 `/home/dx/文档/Hand_Motion/Hand_data/Hawor-project/HaWoR/_DATA/data/mano/MANO_RIGHT.pkl`。入口要求显式模型路径，文档可使用这个现有路径；不复制或提交模型文件。
- 工作区有大量现有迁移改动。新增功能只编辑明确列出的新文件与入口文档，不提交或覆盖这些既有改动。

## 方案选择

1. **推荐：MANO 前向计算 + 现有 dex-retargeting。** 默认 Position，可切换 Vector 和 DexPilot；复用 Gaia 运动学、关节限位和 mimic 处理，无需训练模型。
2. 借用其他手型的 MANO 适配项目：需要去除目标手专用的尺寸及坐标标定，首版引入它的收益有限。
3. 引入物理重定向或学习方法：适合未来手物接触任务，但本次没有物体和接触数据，不纳入首版。

## 输入约定

标准输入为不需要 pickle 的 `.npz`：

| 字段 | 形状 | 含义 |
| --- | --- | --- |
| `hand_pose` | `(N, 45)` | MANO 的 15 个非根关节轴角，单位为弧度；非 PCA 系数 |
| `betas` | `(10,)` 或 `(N, 10)` | 形状参数；省略时为零 |
| `global_orient` | `(N, 3)` | 根部轴角；省略时为零 |
| `transl` | `(N, 3)` | 全局平移，单位米；省略时为零 |
| `fps` | 标量 | 帧率；省略时为 30 |

首版只处理右手，使用平展手的零均值约定，明确设置 `flat_hand_mean=True` 和 `use_pca=False`。不自动猜测 PCA、均值姿态、旋转矩阵或左手数据。空序列、维度错误、非有限数据、不合法帧率以及输入输出路径冲突都必须在求解前报告。

入口还支持 `--demo`：不需要输入序列，在输出目录保存上述标准格式的演示 NPZ。模型文件依然是真实 MANO 前向计算的必要输入。

## 数据流与坐标

1. 用可选的 smplx MANO 后端计算每帧网格和关节点，统一为米；安装说明单独列出 torch、smplx，不让普通视频入口因此增加依赖。
2. 明确构建 21 点顺序：手腕，拇指、食指、中指、无名指、小指各四点，指尖下标为 4、8、12、16、20。MANO 原始 16 关节需要补充网格指尖，并显式重排。
3. 默认固定手腕，将全局平移和根旋转从关节点及网格中去掉，转换到 MANO 手腕局部坐标。禁止再次套用 MediaPipe 相机到 MANO 的转换。
4. Position 使用手腕局部指尖位置和正数缩放；Vector 与 DexPilot 从对应配置读取目标向量及尺寸系数，避免重复缩放。
5. 使用上一帧优化结果初始化下一帧；使用现有低通滤波，并暴露 `--smooth`。
6. 输出完整机器人自由度序列，保存关节名；按名称映射到 SAPIEN 顺序，不能假设 URDF 解析器顺序一致。

固定手腕是首版明确行为。输入中的根运动不驱动机器人底座；世界系跟随、机械臂 IK 和真实硬件控制不在本次范围内。

## 入口与文件职责

- `example/common/mano_sequence.py`：NPZ 校验、演示序列、延迟加载 MANO 后端、21 点转换和局部坐标计算。
- `example/offline/retarget_mano_to_gaia.py`：命令行、算法选择、顺序求解、轨迹导出及可选回放调用。`--help` 不初始化 MANO 或 SAPIEN。
- `example/rendering/render_mano_gaia.py`：SAPIEN 场景、Gaia 加载、人手网格更新、关节名映射和帧率回放。左右并排显示便于比较；按退出键或关闭窗口后释放资源。
- `tests/offline/test_mano_sequence.py`：输入、坐标、点序及演示数据测试。
- `tests/offline/test_retarget_mano_to_gaia.py`：CLI、轨迹、实际 Gaia 求解测试。
- `docs/mano_gaia_workflow.md`：依赖、模型路径、输入约定、演示与用户数据命令。
- `example/README.md`：添加入口链接。

仅导出轨迹时不需要显示器或初始化 SAPIEN。图形回放使用显式 `--show`。

## 输出

默认目录为 `output/mano/`。演示保存 `demo_mano.npz`，机器人轨迹保存 `gaia_mano.pkl`。轨迹复用现有格式，包含：

- `human_data`：`(N, 21, 3)`，米制 MANO 手腕局部关节点。
- `data`：`(N, dof)`，完整 Gaia 关节角，弧度。
- `meta_data`：fps、frame_indices、source_frame_count、joint_names、dof、配置路径、算法、输入路径、模型路径、姿态均值约定、局部坐标约定与缩放参数。

MANO 网格由回放器根据同一序列重算，不把重复的大型顶点序列写入轨迹文件。

## 预计使用方式

```bash
# 生成演示、经过真实 MANO 前向计算并导出 Gaia 轨迹。
python example/offline/retarget_mano_to_gaia.py \
  --demo \
  --mano-model-path /home/dx/文档/Hand_Motion/Hand_data/Hawor-project/HaWoR/_DATA/data/mano/MANO_RIGHT.pkl

# 同步显示运动中的 MANO 人手与 GaiaHand。
python example/offline/retarget_mano_to_gaia.py \
  --demo \
  --mano-model-path /home/dx/文档/Hand_Motion/Hand_data/Hawor-project/HaWoR/_DATA/data/mano/MANO_RIGHT.pkl \
  --show

# 后续有自己的标准 MANO 序列时。
python example/offline/retarget_mano_to_gaia.py \
  --input-path data/mano/my_sequence.npz \
  --mano-model-path /path/to/MANO_RIGHT.pkl \
  --retargeting-type dexpilot \
  --output-path output/mano/my_gaia.pkl
```

以上是待实现的命令接口，不代表入口已经存在。

## 验证与验收

1. 先运行新增测试，确认未实现时失败，然后实现对应功能。
2. 自动测试验证：输入校验、演示姿态确实变化、21 点顺序、单位转换、全局刚体运动消除和输出时间元数据。
3. 使用本机已有 MANO_RIGHT.pkl 做真实前向计算及 Gaia Position 求解：所有帧数一致、关节角有限、优化关节在配置限位内、mimic 关系成立、演示弯指导致输出变化。
4. 对 Vector、DexPilot 各做短序列求解，验证分支不会误用 Position 输入。
5. 运行与轨迹和 Gaia 配置有关的现有回归测试。
6. 有可用 GPU/图形后端时验证 MANO 与 Gaia 同步回放；若图形环境不可用，明确报告图形验证限制，不把离线求解成功等同于可视化通过。

## 自检

输入、输出、手别、单位、姿态表示、姿态均值、关节点顺序、坐标及算法缩放均已明确。首版包含无用户数据时可运行的真实 MANO 演示，不引入视频检测、物体交互或硬件控制。
