# 手套触觉与独立小球联合采集

入口 `examples/glove_mocap_capture.py` 同时接收 BLE 手套的 45 路 ADC 和
FZMotion 的独立小球原始 ID、名称、XYZ，按本机接收时间匹配并保存。
使用用户提供的 LuMoSDK ZeroMQ/Protobuf 接口，默认 TCP 6868。
不依赖 ROS、厂商 DLL/so 或 C++ 编译，不保留旧 UDP 接口。

## 这台 Ubuntu 电脑上的运行方法

```bash
cd /home/dx/文档/Hand_Motion/Hand_data/hdx_tactile_glove-main
.venv-linux/bin/python -m pip install -r requirements-capture.txt

# 先检测并保存动捕散点，10 秒后退出，不连接蓝牙
.venv-linux/bin/python examples/glove_mocap_capture.py --mocap-only --mocap-host 169.254.51.77 --duration 10

# 联合采集，Ctrl+C 停止并刷新记录
.venv-linux/bin/python examples/glove_mocap_capture.py --name TG629-L --mocap-host 169.254.51.77
```

`169.254.51.77` 是运行 FZMotion 的电脑，Ubuntu 的有线地址是 `169.254.51.100/16`。
TCP 接收使用系统路由选择网卡，无需原来的 `--local-ip` 或 `--command-port`。
如果尚未建立 `.venv-linux`，可使用 `python3 -m venv .venv-linux` 创建后安装上述依赖。
蓝牙名称需与实际广播名称完全一致，也可用 `--address` 指定 BLE 地址。
先退出其他正在连接这只手套的程序，再开启手套并运行采集。

## FZMotion 设置

1. 完成相机标定和世界坐标系设置，确认实时画面能看到独立小球。
2. 在“传输设置”选择 FZMotion 电脑与 Ubuntu 相连的网卡地址，例如 `169.254.51.77`。
3. 勾选“散点”，点击“开始传输”。小球无需组成刚体，也无需开启 Crazyswarm 或 VRPN。
4. 若 SDK 无法接收，检查动捕电脑防火墙是否允许 Ubuntu 连接 TCP 6868。

SDK 默认端口为 6868；只有厂商实际配置了不同 SDK 端口时，才使用 `--sdk-port` 修改。
VRPN 3883 是另外的接口，不能用它替换 SDK 端口。
程序只订阅数据，不向动捕电脑发送启停传输或录制指令。

## 终端输出与检测

终端默认每秒显示两次连接状态、累计帧数、最新 ADC 和最新散点。
显示频率不会限制后台接收频率；用 `--print-hz 1` 可降低显示频率。
“最新 ADC”和“最新散点”是各自最近收到的样本，文件中的 `paired` 才是时间配对结果。
无新数据超过 `--data-timeout`（默认 5 秒）时不继续显示旧坐标，并重新订阅 SDK。
首帧等待时间可用 `--connect-timeout` 修改，默认 10 秒。

`--duration 60` 限制采集时长。无动捕帧、有帧但无散点、联合模式没有触觉帧、
或没有形成包含小球的配对时，程序返回失败并在 `metadata.json` 中记录原因。
`--mocap-only` 只要求实际收到独立小球；不产生伪造的触觉值或联合配对。

## 无设备模拟与 Windows

模拟只需 Python 标准库，不连接任何设备，所有记录标注 `mode=demo`：

```bash
.venv-linux/bin/python examples/glove_mocap_capture.py --demo --duration 5
```

Windows PowerShell 可使用项目原有 Python 环境：

```powershell
& .\.venv\python.exe -m pip install -r requirements-capture.txt
& .\.venv\python.exe examples/glove_mocap_capture.py --name TG629-L --mocap-host 169.254.51.77
```

也支持 FZMotion 和采集程序运行在同一台电脑；此时填写 FZMotion 所选网卡 IP，
只在 FZMotion 确实对回环接口传输时使用 `127.0.0.1`。

## 数据内容与时间含义

- 只使用 `Frame.markers` 独立散点，不将 `rigidBodys` 刚体中心或点集当作独立小球。
- 保留原始 ID、名称和 XYZ，不把数组下标当作小球身份，不转换坐标单位或轴向。
- 小球遮挡后在当帧缺失，不用旧位置补齐。FZMotion 若给同一物理球重新分配 ID，会作为新 ID 保存。
- 原样保存 `TimeStamp`、`uCameraSyncTime`、`uBroadcastTime`；单位未确认，不拿这些值与手套时间直接相减。
- 两路样本记录 `received_unix_ns` 和 `received_monotonic_ns`，后者来自 `time.perf_counter_ns()`。
- 每个触觉帧等待默认 30 ms，然后选择接收时间最近的动捕帧；允许同一动捕帧供多个触觉帧匹配。
- `delta_ms = 动捕接收时间 - 触觉接收时间`。用 `--max-delta-ms 10` 可将允许时差改为 10 ms。
- 超过匹配窗口时 `matched=false`、坐标为空，仍保留触觉原始数据。
- 一帧可以按时间匹配成功但当帧无可见小球，此时保留空坐标；`paired_with_markers` 单独统计有球配对。

这是软件接收时间匹配，不等于相机曝光与 BLE 采样的硬件同步。
确认 FZMotion 设置后，可加 `--coordinate-unit mm --up-axis Z` 标注已知单位和轴向；
这些参数只记录信息，不换算数值。

## 输出文件

默认每次在 `datasets/combined/日期_时间_序号/` 创建新会话，不覆盖已有文件。

| 文件 | 内容 |
| --- | --- |
| `glove_raw.jsonl` | 每个有效触觉帧的 45 路 ADC、序号和本机接收时间 |
| `mocap_raw.jsonl` | 每个有效 SDK 帧的原始帧号、源时间戳、独立小球 ID/名称/XYZ |
| `paired.jsonl` | 每个触觉帧及其最近的动捕帧、匹配结果和接收时差 |
| `paired.csv` | 每个配对小球一行，包含该帧全部 ADC；无匹配或无球时保留空坐标行 |
| `metadata.json` | 模式、参数、接口、统计、`capture_ok` 和 `fatal_error` |

CSV 采用 UTF-8 BOM。原有列顺序保留，末尾追加 `marker_name`、`mocap_source_timestamp`、
`mocap_camera_sync_timestamp`、`mocap_broadcast_timestamp`。
`--mocap-only` 时没有触觉或联合记录，坐标保存在 `mocap_raw.jsonl`。
文件每秒刷新，Ctrl+C 时完成剩余记录并关闭文件。

程序不使用厂商显示示例中的 `CONFLATE`（只保留最新一帧），避免主动跳过待处理帧。
应用队列满时明确失败；ZeroMQ 接收缓冲区有界，不能据此承诺全链路无丢帧。
`mocap_frame_gaps` 记录源帧号缺口，也可能来自 FZMotion 配置的传输帧率，不等同于网络丢包数。
连续重复帧被跳过并计数，源帧号回退记录为新的时间段；原始源帧号与本机递增序号均保留。

## SDK 来源与验证

协议来自 `SDK/LuMoSDK__V200R001C00B014.zip` 中的 Python 示例和完整 Protobuf schema；
与 Ubuntu B002 示例的接收端口及散点字段一致。源文件及 SHA-256 见 `sdk/fzmotion/schema_source.json`。
`LusterFrameStruct.desc` 已随项目保存，日常运行无需安装 protoc。

```bash
.venv-linux/bin/python -m unittest discover -s tests -v
```

测试包含固定 Protobuf 字节样本、空散点与刚体区分、拒绝非法坐标/重复 ID、
BLE 分包与校验、ZeroMQ 本机收发、帧号缺口、时间匹配、退出刷新及 CLI 失败状态。

## 双窗口回放已采集数据

```bash
cd /home/dx/文档/Hand_Motion/Hand_data/hdx_tactile_glove-main
.venv-linux/bin/python examples/glove_mocap_replay.py
```

默认从本项目 `datasets/combined` 选择最新的非空 `paired.jsonl`。
可明确指定记录，避免选择其他采集会话：

```bash
.venv-linux/bin/python examples/glove_mocap_replay.py --session datasets/combined/20261113_221935_549887303
```

- 窗口一：当前配对记录中的小尺寸三维散点球，颜色按原始 ID 固定，不标注 ID 或号码。鼠标可以旋转视角。
- 窗口二：45 路 ADC 按顺序分成五组 3×3 热力图，下方显示五组平均 ADC 的整段曲线与当前游标。
- 空格或按钮播放/暂停；左右键或按钮逐帧；拖动时间轴会定位并暂停；`+`/`-` 或按钮调速；Home 回到开头。
- 到结尾自动暂停，再次播放从头开始。关闭任一窗口会关闭两个窗口并退出。

两个窗口使用同一条记录及其保存的配对结果，不重新配对、不插值；未匹配或无球时清空小球。
时间轴来自触觉接收时间，画面刷新率不改变实际回放时长。
通道分组是 1–9、10–18、19–27、28–36、37–45，手指对应和阵列方向需实物确认。
显示原始 ADC，不换算为 N；坐标单位按元数据标注，未知时显示“原始单位”。

可选参数：`--paused` 初始暂停，`--time 10` 从 10 秒处查看，`--speed 0.5` 半速，
`--vmax 1000` 固定 ADC 颜色量程，`--fps 20` 设置画面刷新率。
回放程序只需 `requirements-replay.txt` 的 numpy、matplotlib 和桌面 Tk；不需要 SDK/蓝牙/ROS。

不打开桌面窗口、只导出两个 PNG 预览：

```bash
.venv-linux/bin/python examples/glove_mocap_replay.py --time 10 --save-preview artifacts/combined_replay_preview
```

程序只读 `paired.jsonl` 和 `metadata.json`，不修改原始记录。PNG 写入指定预览目录。
