# 采集工作流

以下命令在 Hand_data 根目录运行；只执行需要的模式。首次使用先按原 SDK 文档准备设备和环境。

```bash
# 只录动捕；FZMotion 勾选散点、刚体、自定义骨骼（灵巧手），开始传输
# 此例假定 FZMotion 骨骼类型为“绝对坐标”，轴向为 Y-up
python3 workflow/capture/mocap.py --mocap-host 169.254.51.77 --duration 10 \
  --skeleton-space world --up-axis Y

# 只录手套；先退出其他占用该手套的程序
python3 workflow/capture/glove.py --name TG629-L --duration 10

# 联合录制
python3 workflow/capture/combined.py --name TG629-L --mocap-host 169.254.51.77 \
  --skeleton-space world --up-axis Y

# 联合录制，同时显示五指触觉热力图和实时平均 ADC 曲线
python3 workflow/capture/combined.py --name TG124-R --mocap-host 169.254.51.77 \
  --skeleton-space local --live-tactile --vmax 500

# 无设备模拟验证，所有结果明确标注 mode=demo
python3 workflow/capture/glove.py --demo --duration 2
# 动捕/联合 demo 还包含明确标注的 22 关节模拟手和旋转刚体
python3 workflow/capture/combined.py --demo --duration 2 --up-axis Y
```

IP 和蓝牙名称应与实际设备一致。`--address` 可改用 BLE 地址，`--sdk-port` 默认为 6868。
`--duration` 指定秒数，否则 Ctrl+C 停止并刷新剩余记录。`--output` 覆盖输出根目录，
默认分别为 `output/mocap`、`output/glove` 和 `output/combined`，内部每次创建新会话。

会话格式兼容原采集器：`glove_raw.jsonl`、`mocap_raw.jsonl`、`paired.jsonl`、`paired.csv` 和 `metadata.json`。
新增 `mocap_packets.bin`，逐包保留 SDK 原始字节和本机接收时间（包括重复包和无法解码的包；demo 不伪造 SDK 包）。
动捕 JSONL 的 `data` 现在包含 `markers`、`rigid_bodies`、`custom_skeletons`、`skeletons` 和 `marker_set_data`；
灵巧手来自 `custom_skeletons` 的 `type=1`，每个关节记录父节点、位置、四元数、置信度和三个姿态角。
刚体还保留跟踪状态、质量、速度、加速度和 SDK 提供的姿态/角速度字段。所有 SDK 数值不换算。
`paired.csv` 保持原有散点/ADC 列，完整刚体和骨架数据读取 JSONL，格式见 [数据说明](../../docs/data_formats.md)。

`--skeleton-space world` 对应 FZMotion 的绝对/世界坐标，`local` 对应相对/局部坐标。
该参数只记录你的传输设置，不会远程修改 FZMotion；不确定时省略，保存为 `unknown`，回放时再指定。
`--up-axis` 和 `--coordinate-unit` 也仅记录已确认的设置。协议不携带骨架坐标模式，不能自动识别。
本说明书对应的默认坐标是 Y-up 右手系；若 FZMotion 已切换 Z-up，应填写 `--up-axis Z`。
独立模式中未启用的数据文件为空，不伪造另一路数据，也不产生联合配对。采集记录所有已解码的有效通知帧，
不是热力图界面的降采样读数。metadata 中的 `capture_ok`、计数和 `fatal_error` 表示录制是否有效。
没有独立散点但有刚体或骨架/灵巧手也可成功录制；空资产帧仍保存，但整段没有资产时报告失败。
统计中的 `*_with_hands` 等表示“包含该类资产的帧数”，并非跟踪质量或每帧资产数量。

独立动捕不启动 BLE，独立手套不启动 FZMotion。联合模式沿用本机接收时间配对，不宣称硬件同步。
默认只录制；手套或联合模式可加 `--live-tactile` 同时显示触觉。
窗口按 `--fps`（默认 20）刷新，曲线显示最近 `--history-seconds`（默认 30）秒的界面采样；
文件仍保存全部接收到的有效帧，界面不会建立第二条 BLE 连接。
关闭窗口或 Ctrl+C 会停止采集，等待接收器清理和队列写完后保存最终元数据。
实时显示需 Matplotlib 和 Tk；当前配置的 capture 环境已包含。录制后的回放见 [展示入口](../display/README.md)。
