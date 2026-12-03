# Offline Video Workflow Implementation Plan

> 此文记录第一轮流程整理；用户随后要求按功能实际迁移文件，当前路径以 [文件迁移清单](../../file_layout_migration.md) 为准。

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task in the current authorized workspace. Steps use checkbox syntax for tracking.

**Goal:** 让视频检测、人手关键点复用、离线重定向和渲染组成一条可解释、可重复运行的流程。

**Architecture:** 公共逻辑放在 example/vector_retargeting，保留已有 CLI 作为薄入口。trajectory_io 负责数据兼容和时间线，video_pipeline 负责检测与重定向，渲染器消费统一数据。

**Tech Stack:** Python 3.10、NumPy、OpenCV、MediaPipe、tyro、现有 dex-retargeting、SAPIEN。

## Global Constraints

- 限定在已确认的视频检测与离线重定向范围。
- 保留用户已有未提交修改，原始数据和真实机械手控制脚本不搬迁、不删除。
- 不自动提交或切换分支，所有改动留在当前工作区供用户查看。
- position_scale 默认 1.4；vector/dexpilot 的缩放仍来自 YAML。
- 旧 pickle 和旧入口继续可用；显式输出目录必须生效。
- 测试命令统一前缀：`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 MPLCONFIGDIR=/tmp/dex-retargeting-mpl /home/dx/anaconda3/envs/dex_retarget/bin/python -m pytest`。

### Task 1: 轨迹读写与时间线

Files: 新增 trajectory_io.py、tests/test_offline_video_pipeline.py。

Interfaces: `load_trajectory(path, require_human=False, require_robot=False) -> dict`，`save_trajectory(path, human_data, meta_data, data=None) -> dict`，`playback_indices(meta_data, sample_count) -> ndarray`，`trajectory_fps(meta_data) -> float`。

- [x] 写行为测试：原始 `(N,21,3)` 数组和旧 human_joint 字典均读为 human_data；错误维度与长度必须拒绝。
- [x] 写时间线测试：frame_indices=[1,3]、source_frame_count=5 对应播放样本 [0,0,0,1,1]；旧文件按连续帧和 30 FPS。
- [x] 运行 `tests/test_offline_video_pipeline.py -q -p no:cacheprovider`，确认因功能缺失失败。
- [x] 实现数组、字段、时间信息校验和 pickle 读写；原样保留未知元数据。
- [x] 重跑同一测试，确认通过。

### Task 2: 共享检测与离线重定向

Files: 新增 video_pipeline.py、detect_human_from_video.py、retarget_from_pickle.py；整理 detect_from_video.py、detect_and_visualize_from_video.py；profiling 检测脚本改为兼容入口。

Interfaces: `compute_retargeting_ref_value(retargeting, joint_pos, position_scale=1.4)`；`build_default_retargeting(robot_name, retargeting_type, hand_type)`；`process_video(video_path, output_path, hand_type, *, retargeting=None, config_path=None, output_video_path=None, selfie=False, position_scale=1.4, max_frames=None, overlay=None, detector=None) -> dict`；`retarget_trajectory(trajectory, retargeting, config_path, position_scale=1.4) -> dict`。

- [x] 添加小型真实视频 fixture，检测器仅替换外部 MediaPipe 推理，验证第 1 帧漏检后 frame_indices=[0,2,3]、视频仍为 4 帧、明确输出目录生效。
- [x] 添加 position/vector 参考量测试、左手传递和异常清理测试。
- [x] 先跑测试确认失败，再实现流式检测、资源释放和 CLI 委托。
- [x] 添加离线关键点重定向测试：使用真实 Gaia 配置构建器，结果形状为有效帧数乘完整 dof，时间元数据保留。
- [x] 把原检测源码字符串测试改为行为测试，验证真实入口得到同一数据契约。
- [x] 重跑 Task 1 和 Task 2 测试。

### Task 3: 接通渲染与已有消费者

Files: 修改 render_robot_hand.py、render_robot_hand_with_human.py、export_thumb_tip.py、profiling/profile_online_retargeting.py、profiling/publish_human_hand_skeleton_rviz.py、tests/test_profiling_render_cli.py、tests/test_render_robot_hand_with_human.py。

Interfaces: 渲染函数签名保持不变，meta_data 携带 fps、frame_indices 和 source_frame_count。

- [x] 添加消费者测试：旧 human_joint 文件可被带人手渲染入口读取；新数组格式可导出拇指关键点；关节轨迹与人手轨迹长度不符时拒绝。
- [x] 先观察上述测试失败，再接入统一读取器。
- [x] 渲染循环使用 playback_indices，视频写入器使用 trajectory_fps；带人手渲染复用已有 OmniHand/Gaia URDF 处理。
- [x] 将缺失脚本的 profiling 文本测试替换为关键点离线重定向真实行为测试，不重建缺乏依据的旧实验脚本。
- [x] 运行非 optimizer 测试集，检查原有通过项仍通过。

### Task 4: 文档和实际视频检查

Files: 新增 docs/offline_video_workflow.md；更新根 README、vector README、profiling README 和 .gitignore。

- [x] 编写从仓库根目录运行的三组完整命令：直接检测重定向、检测一次多次离线重定向、渲染及人手同步渲染。
- [x] 说明默认路径、position_scale、局部坐标系、漏检播放策略、旧 pickle 兼容和依赖环境。
- [x] 仅忽略生成输出目录和缓存，保留现有输入样例、已跟踪数据。
- [x] 执行真实视频短片检测与 Gaia/OmniHand 重定向，输出写入 /tmp。
- [x] 运行所有相关测试和改动文件静态检查，检查 git diff；单独报告图形渲染和已知基线限制。

## Self-review

范围、旧入口、旧数据、坐标系、缩放、时间线、错误清理与文档均在上述任务中覆盖。所有公共函数的名称和参数与设计一致。实现结束后记录实际验证结果。


## 实施结果（2026-11-02）

已完成四项任务，改动保留在用户当前工作区。公共视频循环、轨迹兼容层、独立关键点入口、离线重定向入口与渲染时间线均已接通。附带修正 position 骨架绘制错误查询 Pinocchio universe frame 导致的底层中止。

- 非 optimizer 测试：87 passed、1 skipped；跳过的是不存在的旧 vector 实验脚本测试。
- 改动 Python 文件的 Ruff 检查与格式检查通过。
- 实际 MediaPipe 视频检测、Gaia vector 与 OmniHand position 重定向，以及 profiling Gaia position 调试 MP4 已完成（前 12 帧）。
- 五份实际旧 pickle 成功兼容读取。
- 独立只读审查的两个反馈（源文件覆盖保护、异常资源释放）已修正并复核。
- SAPIEN 渲染命令已执行，但在 Scene 创建阶段被当前 Vulkan ErrorExtensionNotPresent 阻断；机械手渲染 MP4 尚未得到运行验证。该限制记录在使用指南中。
