# 数据输入与输出

本次保留既有格式和时钟含义，不把不同数据源强行转换为同一种格式。

| 文件 | 内容与读取方 |
| --- | --- |
| `glove_raw.jsonl` | 每行原始手套样本：序号、本机接收时间和 `data.adc` 45 个整数；触觉展示直接读取 |
| `mocap_raw.jsonl` | 每行 SDK 样本，保留源帧号、源时钟、独立散点、刚体、骨架/灵巧手和点集；动捕展示直接读取 |
| `mocap_packets.bin` | 带本机接收时间的完整 SDK 数据包，供后续重新解析，不直接作为回放输入 |
| `paired.jsonl` | 原触觉帧、最近动捕帧、匹配标记与时差；用于联合展示，也可提取触觉 |
| `paired.csv` | 联合帧按小球展开；未匹配/无球时保留空坐标行 |
| `metadata.json` | 采集模式、参数、统计、时间/单位说明、成功标记和错误 |
| `.fmdata` | 原有已验证散点布局可直接回放；已验证的刚体/灵巧手布局通过 `workflow/data/convert_fmdata.py` 转为会话 |
| MANO 动作 `.npz` | 已支持的 `poses (N,48)`、`betas`、`fps`、`flat_hand_mean`、原帧号等字段 |
| 机器人轨迹 `.pkl` | 沿用 `human_data`、`data`、`meta_data`，包含原帧号和关节名 |

JSONL 回放使用本机 `received_monotonic_ns` 的相对秒数；fmdata 使用原录制时间。

`workflow/data/convert_fmdata.py` 输出的 JSONL 使用同一回放结构，但其 `received_monotonic_ns`
明确表示离线时间线：`(source_timestamp - 首帧 source_timestamp) * 1000`，不是实测本机接收时间。
记录标为 `timestamp_basis=fmdata_source_elapsed`，元数据为 `mode=fmdata_conversion`；
原始微秒时间戳保留在 `data.source_timestamp`，不会生成手套记录或伪造 SDK 二进制包。

转换会话中 `data.markers` 包含独立散点及刚体/灵巧手的实测标记点，便于现有回放器显示和核对骨架；
`data.independent_markers` 单独保留独立散点，资产内部的 `observed_markers` 保留各自标记点。
这些列表使用同一原始 ID，不把模板点或未观测关节作为实测点。
`data.rigid_bodies` 和 `data.custom_skeletons` 沿用 SDK JSONL 的姿态结构；
未解释的刚体状态/浮点字段另存为 `source_flags`、`source_float_fields`，不擅自指定物理单位。
手部局部/世界模式由同帧具名标记点验证，关节父级来自文件的配置块。
经实测标记点验证而提升展示置信度的关节同时保留 `source_confidence` 和 `marker_verified`；
仅支持下游位置计算的不可见结构节点带 `transform_verified`，不会补画未观测节点。
`metadata.json` 包含源文件路径、SHA-256、原配置块及解析范围，`conversion_report.json` 给出帧数、缺点统计与几何核对误差。
联合时差是接收时间差，不是相机曝光与 BLE 采样的硬件同步。未知单位仍标记为未知，不擅自换算。

## SDK 资产字段（format_version=2）

旧的 `data.markers` 和 `rigid_body_count` 保持兼容。新录制的 `data` 增加：

- `rigid_bodies`：`id/name/x/y/z/qx/qy/qz/qw/is_tracked/quality_grade`，以及 `speeds`、`acceleratedSpeeds`、`eulerAngle`、`palstance`、`accpalstance`。这些嵌套向量保留 SDK 原字段名称。
- `custom_skeletons`：`id/name/type/bones`；`type=1` 表示 FZMotion 灵巧手，左右手分别是独立资产。
- `skeletons`：`id/name/is_tracked/bones/robot_name/hand_type_name/motor_angles/hand_motor_angles`。
- `marker_set_data`：`name/markers`，与独立散点分开保存，不混用 ID。

`bones` 的元素包含 `id/name/parent_id/x/y/z/qx/qy/qz/qw/confidence/angle_x/angle_y/angle_z`。
ID 在各资产内部解释；不同手的关节都可以使用 0..21。四元数存储顺序为 `(qx,qy,qz,qw)`，
数值原样保存，只在显示旋转时归一化。`metadata.skeleton_space` 为 `world/local/unknown`，
由采集命令声明，必须匹配 FZMotion 传输设置；本协议的帧数据不能自行证明该设置。
角度和位置单位未获确认时保持 `unknown`。联合 `paired.jsonl` 内嵌同样的完整动捕 `data`。
`paired.csv` 只包含原散点/ADC 表，不包含新增刚体/骨架字段。

原始包文件按接收顺序重复以下结构，无文件头：

```python
header = struct.pack('<QQI', received_unix_ns, received_monotonic_ns, len(packet))
# 写入 20 字节 header，然后写入 len(packet) 字节的 SDK Protobuf payload。
```

包括解码失败和重复源帧号的数据包；`metadata.counts.sdk_packets` 是包数，
`counts.mocap` 是进入结构化 JSONL 的已解码非重复帧数。demo 和仅手套模式的包文件为空。
队列或磁盘错误仍会报告录制失败；存档不宣称恢复未到达本机的网络数据包。

原始数据位于 `data/capture/`、`data/mocap/`、`data/retargeting/` 和 `data/mano/`；新结果写入根 `output/`。历史 HaWoR 的 `world_space_res.pth` 等原生数据并非这里的标准 MANO 动作 NPZ；当前不提供两者转换器，视频提取后端已随 HaWoR 工程删除。

详细参数和原格式约定见旧 [联合采集说明](legacy/hdx/COMBINED_CAPTURE.md) 与
[MANO 工作流历史说明](legacy/dex/mano_gaia_workflow.md)。

## FZMotion → Gaia AKO 结果

`workflow/retargeting/fzmotion_gaia.py` 将厂家 22 节点右手骨架的 `0..16,18..21` 映射到标准 21 点顺序；节点 17（PinkyLittle）仍参与小指 FK，但不作为独立关键点。源位置单位必须明确，内部统一为米，角度为弧度。人体点先消除手腕刚体变换，随后由上游 AKO 按腕点/食指根/小指根对齐到机器人掌部。

`trajectory.npz` 使用 `allow_pickle=False` 可读取：`times` 为相对于原记录首帧的真实接收秒数；`receipt_monotonic_ns`、`source_indices`、`frame_numbers` 保留原始定位。`human_points/targets` 为 `(N,21,3)`，`controls` 为 `(N,16)`，`angles` 为 `(N,20)`。`observation_valid` 表示输入几何可用，`valid` 还要求 AKO 求解成功；`statuses` 记录无效原因，`solver_status=-1` 表示没有可用求解状态。无效角度是 NaN，不进行插值。`confidence` 保留原始 SDK 置信度；末端点的散点验证和结构节点推断另存于 manifest 的 `sampled_quality`。

`tip_error_m (N,5)` 比较对齐缩放后的人手腕部相对指尖与机器人几何代理指尖；`direction_error_deg (N,5)` 比较末节到指尖向量方向；`pinch_distance_error_m (N,4)` 比较拇指与其他指尖间距离。这些是未加权几何诊断，没有应用 AKO 内部的捏合距离收缩，不能当成优化器 loss 或实测接触精度。

`gaia_right.pkl` 仅包含 `valid=True` 帧，其 `meta_data.frame_indices/timestamps_s/source_frame_numbers` 分别保留原始记录索引、精确秒数及设备帧号。`trajectory.npz` 与本入口回放保留全部采样时间和无效状态，旧渲染器只按名义 FPS 与原始帧索引显示。原始记录的 `metadata.json` 不会被改写。

`docs/legacy/` 中的命令是归档记录，当前执行方式见 [工作流导航](../workflow/README.md)。保存元数据中的历史资源路径通过 `resources/migration_manifest.json` 定位迁移后的文件，不改写原始输入字节。
