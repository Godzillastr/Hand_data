# 为实机回放显式选择本次录制

**Goal:** 将 RMRobotProject 的 Notebook 和规划脚本接到 `20261130_224633_422754242` 原时间 33.99–68 秒。只生成与验证数据，不执行设备动作。

**Architecture:** Hand_data 提供离线准备入口，生成完整原时轴的相对手腕 NPZ、指定区间（含两侧采样邻点）的 AKO 手指结果和 `recording.json`。RMRobotProject 使用一个 `--recording` 参数加载这份清单并在连接设备前核验来源、时间、帧号与有效性；Notebook 显式配置清单和区间。保留旧入口未传清单的行为。刚体 ID 与标记点从清单传入，单位显式为 mm。

## Manifest interface

`schema_version=1`, `session`, `source`, `source_sha256`, `wrist`, `wrist_sha256`, `hand_dir`, `hand_trajectory_sha256`, `hand_manifest_sha256`, `start_s=33.99`, `end_s=68.0`, `unit='mm'`, `hand_name='RightHandSys1'`, `rigid_name='Rigid1'`, `rigid_id=3`, `marker_ids=[20300,20301,20302]`。所有路径为绝对路径。

Wrist NPZ: `time_s` 对应每个原始动捕行、`position_mm` 为物体局部手腕位置、`rotation_object_hand` 为物体到手腕的相对旋转、`valid`、`frame_numbers`。Hand NPZ 保持现有 AKO 结构，`source_indices` 必须是完整原始文件的索引，`times` 为原录制时间。选择区间两侧有采样邻点，保留插值/片段取样所需覆盖范围。

## Tasks

- [x] 准备模块和测试：计算相对手腕，支持 AKO 显式原文件采样索引，保存来源校验和、区间与刚体配置；生成本次实际数据。
- [x] 暂存修改 RMRobotProject 的解析/回放/规划/Notebook：`--recording`，动态刚体与标记点，原时轴区间，连接前来源与有效性校验，计划来源留档；测试兼容旧数据。
- [ ] 审查两部分、安装工作区外已验证的修改；实际离线生成短区间预览或几何求解验证新来源能进入原臂手联合流程；再核对完整 33.99–68 数据入口。
- [ ] 交付 Notebook 中需要运行的具体单元和输入配置，明确数据生成与设备执行的边界。

**Workspace:** RMRobotProject 已有未提交修改，外部文件先复制到 `/tmp/rm65_recording_stage` 修改和测试，安装前逐文件校验原始内容，保留现有改动。无需创建或改写用户 Git 分支。

## Progress / recovery

- 原输入已生成在 `output/retargeting/20261130_224633_422754242_rm65_gaia_33.99-68/recording.json`，2,800 个 AKO 采样全部有效，时间覆盖 33.988885252–68.008480905。相对手腕保留全部 21,238 个原始索引。
- 准备模块独立审查发现并修复两项：验证区间内全部原始帧的刚体/标记身份；拒绝手腕未跟踪和非有限置信度。5 个新测试通过，实际原始区间重新验证并与已生成 wrist NPZ 逐值相等。复审通过。
- 外部四个脚本、Notebook 和新测试已通过权限工具安装，原始文件在 `/tmp/rm65_recording_stage/original`。43 项外部测试通过（13 新、30 既有设备替身测试），另有 12 项既有 FZMotion/AKO pytest 通过。运行 pytest 使用 `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`，避开宿主 ROS 自动插件缺少 lark 的环境问题。
- Notebook 已显式选择该清单、33.99–68 秒和当前实测标定；清除了历史输出及计数。源文件改变前逐文件确认与原快照一致。
- 用户新增要求查看实际“机械臂＋机械手”重定向效果。0.2 秒短段联合求解通过：拇指最大误差 0.153 mm，已渲染双视角短片 `output/validation/rm65_gaia_33.99-34.19_dual.mp4`。
- 整段一次求解进程以 143 中断，无完整输出。改为 `output/validation/build_rm65_joint_chunks.py` 逐段保存到 `output/validation/rm65_joint_chunks_33.99-68/`；每次 `--max-chunks 5` 可以继续，全部 28 段后自动拼接 `output/validation/rm65_gaia_33.99-68_preview.npz` 和 summary.json。一段使用上一段末态作初值，拼接去除重复边界并验证时间严格递增。
- 完整 NPZ 出现后运行 `MUJOCO_GL=egl ../.venvs/mimic/bin/python output/validation/render_rm65_joint_dual.py output/validation/rm65_gaia_33.99-68_preview.npz --output output/validation/rm65_gaia_33.99-68_dual.mp4`。该渲染器给出全臂与手部近景，避免旧摄像机裁掉机械臂。需要检查中间和末尾截图及 summary 后交付。
- 视频采用录制首个选段 Rigid1 位姿，经 `hardware_20261130T155529_599102Z_ef30e9/base_pose_calibration_155704_477108Z.json` 转到基座系。它是固定参考目标的离线几何仿真，不是实时现场目标或设备执行计划；标定独立验证仍未完成。全过程未连接设备。
