# 数据展示与实时触觉录制

带 `--input` 的回放只读取文件，不需要开启手套、蓝牙或 FZMotion，使用配置中的 `display` 解释器。
联合入口另支持 `--live`：使用 `capture` 解释器实时录制手套及动捕，并显示触觉热力图与曲线。

```bash
# 一边录制手套/动捕，一边显示五指触觉；按当前设备填写名称和 IP
python3 workflow/display/glove_mocap_replay.py --live \
  --name TG124-R --mocap-host 169.254.51.77 --skeleton-space local \
  --vmax 500 --history-seconds 30

# 无设备模拟：自动录制 5 秒并关闭窗口，数据标注 mode=demo
python3 workflow/display/glove_mocap_replay.py --live --demo --duration 5 --vmax 1500
```

实时模式每次新建 `output/combined/时间戳目录`，不需要 `--input`，也不能同时指定离线输入。
同一条 BLE 接收链路保存全部有效触觉帧，界面按 `--fps`（默认 20）取最新帧刷新；
曲线保留最近 `--history-seconds`（默认 30）秒的界面采样，不是完整录制数据。
五组按当前手套对应为拇指、食指、中指、无名指、小指；`--vmax` 默认 500。
动捕散点、刚体、灵巧手及原始 SDK 包仍同时记录；实时窗口显示触觉，录制后用下面的回放命令查看动捕。
关闭窗口或 Ctrl+C 停止接收，并等待剩余数据写完；也可用 `--duration` 自动结束。
`--live --help` 查看采集参数，`--output` 指定新录制的输出根目录。

```bash
# 动捕：SDK 会话回放散点、刚体及灵巧手骨架
python3 workflow/display/mocap.py --input output/mocap/会话目录
python3 workflow/display/mocap.py --input "data/mocap/Data 2026-11-11 21-43-31.fmdata"

# 触觉：优先读取会话内 glove_raw.jsonl，也可直接指定 paired.jsonl
python3 workflow/display/tactile.py --input data/capture/combined/20261113_221935_549887303 --vmax 500

# 联合：已有 paired.jsonl，保留原双窗口效果
python3 workflow/display/glove_mocap_replay.py --input data/capture/combined/20261113_221935_549887303

# 录制未填写坐标模式时，按 FZMotion 实际设置补充；local 表示相对坐标
python3 workflow/display/glove_mocap_replay.py --input output/combined/会话目录 --skeleton-space local

# 关闭独立散点显示，视野只按骨架/刚体缩放；骨架关节和连线仍保留
python3 workflow/display/glove_mocap_replay.py --input output/combined/会话目录 --hide-markers

# 无桌面预览导出，生成 tactile.png
python3 workflow/display/tactile.py --input data/capture/combined/20261113_221935_549887303 \
  --start 10 --save-preview output/previews/tactile
```

离线回放必须提供 `--input`。支持 `--start`、`--speed`、`--paused`、`--fps`、`--save-preview`；
触觉色标通过 `--vmax` 设置。`--fps` 只改变画面刷新率，不修改录制时间。交互控件为播放/暂停、前后帧、时间滑块和倍速；
键盘空格、左右键、`+`/`-` 与控件对应。只触觉窗口有自己的控件，不依赖隐藏的动捕窗口。

动捕窗口同时显示独立散点、刚体位置/姿态轴（红 X、绿 Y、蓝 Z），以及灵巧手的关节和骨架连线。
`--hide-markers` 可关闭独立散点显示，并将其排除在视野范围计算之外；原始散点数据仍用于骨架坐标校验，不修改录制文件。
灵巧手按 SDK 的父节点 ID 连接，左右手的节点 ID 各自独立；相对坐标会逐级叠加父节点旋转和偏移，绝对坐标直接使用 XYZ。
其他 SDK 骨架也按其父节点绘制。这里展示的是记录的骨架，不是机器人网格模型或硬件控制。
回放优先读取 `metadata.json` 中的 `skeleton_space`，可用 `--skeleton-space world/local` 只读覆盖。
坐标模式未知时显示提示并暂不绘制骨架，散点和刚体仍可查看，避免猜测导致手形错误。
置信度不大于零的关节不显示；相对模式下其子节点也暂不显示。未跟踪刚体不显示；零四元数的刚体只显示位置并提示。
缺失资产和未匹配帧不保留旧位置。触觉显示五组连续 9 通道原始 ADC，
手指对应关系需实物确认，没有力标定。联合回放使用原配对结果，不重新配对。

联合入口遇到空/缺失的 `paired.jsonl` 时会检查同一会话：只有动捕原始记录则提示后仅显示动捕窗口，
只有触觉原始记录则仅显示触觉窗口；两路原始记录都存在却没有配对时，提示使用各自的独立入口，
不自动重新配对，也不伪造另一数据源。录制失败原因会在终端保留提示，回放不修改原会话文件。

已提供的真实 SDK 录制中，存在标准 22 关节灵巧手的父节点字段全部省略、且子关节实际采用局部变换的情况，
即使会话参数声明 `world`。针对这类完整且名称/ID 与说明书一致的标准手，回放会提示采用说明书的层级。
只有同帧具名散点独立验证了坐标变换，才会在显示时适配实际坐标模式，并显示提示；不会修改原始坐标或元数据。
原置信度为零的节点，只有其计算位置与当前对应散点一致时才显示；未观测的中间节点可用于已验证子节点的坐标换算，
但自身保持隐藏。其他骨架仍严格使用记录的父级、坐标模式和置信度，不推测拓扑。

旧的散点录制仍能回放；当时没有保存的骨架/刚体姿态无法补回。直接传入 `.fmdata` 的旧入口仍只解析已验证的散点布局；
包含刚体和灵巧手的新布局先按下节转换，再回放输出会话。`mocap_packets.bin` 是原始包存档，不是展示入口的输入格式。

fmdata 解析与专用浏览器实现位于 `modules/mocap/fmdata.py` 和 `modules/visualization/fmdata.py`。正式离线展示使用本页入口。

若窗口无法打开，先用 `--save-preview` 检查数据，再确认展示解释器有 Matplotlib 和 Tk 桌面支持。

## fmdata 转换为动捕会话

已验证 `workflow/data/Data 2026-11-27 20-58-07.fmdata` 的 Motar-3.1.0.1 / V100R001C01B024
刚体及自定义灵巧手布局。该文件已转换到 `output/mocap/20261127_205807_fmdata`，可直接回放：

```bash
python3 workflow/display/mocap.py --input output/mocap/20261127_205807_fmdata

# 只导出预览，不打开桌面窗口
python3 workflow/display/mocap.py --input output/mocap/20261127_205807_fmdata \
  --start 8 --save-preview output/previews/20261127_205807_fmdata

# 需要重新转换或处理同布局文件时，指定一个尚不存在的输出目录
python3 workflow/data/convert_fmdata.py \
  --input "workflow/data/Data 2026-11-27 20-58-07.fmdata" \
  --output output/mocap/20261127_205807_fmdata_new
```

输出包含 `mocap_raw.jsonl`、`metadata.json`、`conversion_report.json`，不会覆盖已有会话。
该录制有 6103 帧、约 19.686 秒，每帧 3 个独立散点、1 个刚体、1 只含 22 个关节记录的右手。
刚体和手部的实测标记点也一并保存和展示；3 帧各缺少 1 个手部标记点，按原样保留。
手部局部坐标经同帧实测标记点验证，写入 `skeleton_space=local`；未确认的向上轴写为 `unknown`，
转换时可用 `--up-axis Y` 或 `--up-axis Z` 填写已确认的设置。
原置信度为零的关节，仅在对应当前标记点验证其位置时展示；原值保留在 `source_confidence`。
没有观测支持的拇指不补画。源文件不修改，时间线沿用文件的微秒时间戳，格式细节见 [数据格式](../../docs/data_formats.md)。
此转换器只支持已验证布局；普通骨架、其他版本或非空未知字段会报错，不静默跳过。
