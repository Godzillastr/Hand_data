# Retargeting workflows

`run.py` applies the existing MANO Position retargeter. `compare.py` compares the supported mimic algorithms. Existing source and model options are preserved; use `--help` for them. Outputs default to `output/retargeting`; neither workflow renders by default. Add `--render` to export videos. All commands support `--python`; comparison additionally supports `--mimic-python`.

MANO input is an existing validated motion NPZ, with a separately available model. Video extraction is no longer included after removal of the HaWoR backend. These workflows never control hardware. See [algorithm details](../../docs/algorithms.md).

For saved keypoint PKL/NPZ inputs, use `run.py --source keypoints --input-path human.pkl --retargeting-type position`. `vector` and `dexpilot` are also supported. `--robot-name` selects the existing robot configuration; saved handedness is respected. This mode exports trajectories without rendering. Robot trajectory rendering lives in `modules/visualization/robot_render.py`; the three new display workflows are for mocap and tactile recordings.

Third-party cores live in `third_party/`; robot assets live in `resources/robots/hands/`. Default MANO sample and model are `data/mano/interhand_sample.npz` and `resources/mano/MANO_RIGHT.npz`. Historical commands under `docs/legacy/` describe the archived layout; use the workflow entries here for current runs.

## FZMotion → Gaia：七种方法的 2×4 对比

入口为 `fzmotion_gaia_compare.py`，输入与 `fzmotion_gaia_ako.py` 相同。第一格是对齐/缩放后的 **FZMotion skeleton**，其余依次为 **Joint Angle、Position、Vector、Keyvector、DexPilot、Hybrid、AKO**。每种方法独立求解真实关节轨迹，并使用同一 Gaia 右手模型显示。

```bash
# 计算七种方法并保存 comparison.png；输出目录必须不存在
python3 workflow/retargeting/fzmotion_gaia_compare.py \
  --session output/combined/20261116_161749_948858866 --unit mm \
  --output output/retargeting/my_seven_method_comparison \
  --snapshot-times 0 5.8 11.566059435

# 本会话已生成结果：打开同步回放窗口，不重新求解
python3 workflow/retargeting/fzmotion_gaia_compare.py --replay \
  --output output/retargeting/20261116_161749_948858866_gaia_comparison --show

# 从已有结果导出指定时刻的 PNG，不打开窗口
python3 workflow/retargeting/fzmotion_gaia_compare.py --replay \
  --output output/retargeting/20261116_161749_948858866_gaia_comparison --time 5.8
```

默认输出为 `output/retargeting/<会话名>_gaia_comparison/`。每次计算自动导出 `comparison.png`；`--time` 决定该图的时间，`--snapshot-times` 另存一组图片。截图采用指定时刻之前最近的采样帧，图顶部标出实际帧时间和源帧号。`--show` 打开初始暂停的交互窗口，共享时间滑块、Play/Pause、空格、左右键逐帧与倍速；旋转或缩放一格后松开鼠标会同步八格视角。绘图耗时较长时，播放按时间选择帧，可能跳过部分显示帧。

`--methods` 接受下面七个名称，须各出现一次；传入顺序即显示顺序：

```bash
--methods joint_angle position vector keyvector dexpilot hybrid ako
```

保留 `--session`、`--unit`、`--hand-name`、`--skeleton-space`、`--fps`、`--scale`、`--smooth`、`--max-frames`、`--inspect` 和 `--python`。例如先加 `--max-frames 10` 做短片段检查。主程序及五种 mimic 方法使用 `config/runtime.json` 的 `mimic` 环境；Position/Vector 使用 `retargeting` 环境，也可通过 `--dex-python` 覆盖。现有环境无需合并安装。

输出包括共享的 `input.npz`、`manifest.json`、`model/`，七个方法目录下的 `trajectory.npz` 和 `method.json`，以及 `summary.csv/json`。轨迹保留相同采样时间、源帧号、20 个具名关节角（rad）、16 个主动变量、有效状态、求解时间及公共几何指标。缺失或求解失败帧保存 NaN，窗口明确标为 `INVALID`；机器人仅为显示保持上一有效姿态。

比较统一了手掌坐标对齐、固定尺度、Gaia 限位/耦合、指尖网格代理和可选额外平滑；Position/Vector 使用派生 URDF 的同一指尖位置，关闭其额外缩放与低通滤波。DexPilot 使用仓库中的 mimic 实现。`summary` 同时报告每种方法自身有效帧和七种方法共同有效帧上的指尖位置、末节方向、拇指与其余指尖间距误差。各方法优化目标不同，几何误差不能直接等同抓取性能；Joint Angle 是关节角映射基线，仍受人体/机器人关节轴和零位差异影响。这一入口只处理离线数据，不控制实物。

## FZMotion 灵巧手 → Gaia 右手 / AKO

`fzmotion_gaia_ako.py` 直接读取采集会话里的 `mocap_raw.jsonl`，选择 `RightHandSys0` 的 22 节点灵巧手骨架。它不需要 MANO 模型、视频检测或手工指尖 ID 映射。使用 `config/runtime.json` 的 `mimic` 环境；`--python` 可覆盖解释器。

```bash
# 检查资产、帧数和原始单位声明，不加载 AKO
python3 workflow/retargeting/fzmotion_gaia_ako.py \
  --session output/combined/20261116_161749_948858866 --inspect

# 本会话的位置单位已由用户确认是 mm；默认按接收时间抽样至约 20 Hz
python3 workflow/retargeting/fzmotion_gaia_ako.py \
  --session output/combined/20261116_161749_948858866 \
  --unit mm

# 回放已有轨迹：左侧是对齐/缩放后的人手，右侧是 Gaia 网格与目标指尖
python3 workflow/retargeting/fzmotion_gaia_ako.py \
  --replay \
  --output output/retargeting/20261116_161749_948858866_gaia_right_ako

# 无桌面环境只保存 PNG，不重新拟合
python3 workflow/retargeting/fzmotion_gaia_ako.py \
  --replay \
  --output output/retargeting/20261116_161749_948858866_gaia_right_ako \
  --save-preview output/retargeting/20261116_161749_948858866_gaia_right_ako/preview.png
```

默认输出到 `output/retargeting/<会话名>_gaia_right_ako/`。若目录已存在，拟合会拒绝覆盖；检查已有结果请用 `--replay`，重新拟合请用新的 `--output`。回放支持 Play/Pause、空格、左右键逐帧、时间滑块和倍速；默认初始暂停。拟合本身不打开窗口，可同时加 `--save-preview ...png`。

输出内容：

- `trajectory.npz`：全部采样帧、实际接收时间、原帧号、21 点观测、对齐目标、16 个主动变量、20 个关节角、有效状态和误差；无效关节角保持 NaN。
- `gaia_right.csv`：每个采样帧的状态、时间及 20 个具名关节角（弧度）。
- `human_keypoints.pkl`、`gaia_right.pkl`：仅有效帧，兼容现有关键点读取器/机器人渲染器；元数据保存原始帧索引和精确时间。精确回放应使用本入口的 `--replay`，旧渲染器按名义 FPS 播放。
- `manifest.json`：输入哈希、单位来源、节点映射/置信度、结构节点推断、尺度标定、AKO 配置、求解状态统计、限位/耦合关系及几何误差。
- `model/right_hand.xml`：本次使用的 Gaia 运动学模型，引用仓库中的原始网格资源。

原始元数据单位为 `unknown` 时必须明确提供 `--unit mm/cm/m`；不会自动把看起来像毫米的数据当作毫米。`--hand-name` 可选择其他同定义的右手资产，`--skeleton-space local/world` 可指定已确认模式，默认使用同帧具名散点验证坐标模式并恢复厂家遗漏的父级字段。模式与散点证据冲突会报错。

默认尺度是在首个有效采样帧上，由腕点/食指根/小指根三个点的成对距离比例中位数标定，并在整个序列保持固定。人体与机器人掌部比例不同，这只是初始标定，不保证指尖最优；`--scale 1.4 --output output/retargeting/my_scale_trial` 可以显式试验新的固定比例。`--max-frames 10` 限制采样帧数；`--fps` 支持 1–120。默认额外平滑 `--smooth 1`，保留 AKO 自身关节运动正则；更小的 alpha 会增加输出平滑和滞后。

抽样按相邻实际样本的接收时间间隔执行，避免接收抖动造成非末尾样本过密；为保留录制终点，最后一个间隔允许短于 `1/fps`。缺失父级与完整厂家父级两种骨架都使用相同的散点证据验证。

低置信度的 Thumb1 和 PinkyLittle 仅作为骨架结构变换，不宣称它们是独立观测；其他必需节点要求正置信度或当前具名散点验证。缺失观测、零四元数、退化骨段及求解失败不会补造角度，回放只为连续显示保持上一有效姿态。AKO 使用 wrist、pinch、distal orientation 目标；末节方向不等于每个内部关节姿态都完全匹配。指尖是 Gaia 末节网格几何代理，报告的误差不代表真实接触精度。

## Gaia 实物与 AKO 动画同步

`fzmotion_gaia_sync.py` 同步原单方法 AKO 轨迹与两栏动画。默认轨迹为
`output/retargeting/20261116_161749_948858866_gaia_right_ako`。
新程序独立使用 `notebooks/replay_gaia_ako_sync.ipynb` 中的机械/软件回零及连接生命周期代码，原发送 notebook 和 `replay_on_hand()` 保持不变。

完整运行主流程位于 `workflow/retargeting/fzmotion_gaia_sync.py` 的 `main()`：解析参数、选择动画环境、检查轨迹和 SDK 环境、处理 dry-run、准备日志、显示暂停首帧、启动硬件进程、等待窗口或无窗口回放、清理并输出结果。各阶段有中文说明；硬件通信和绘图细节留在各自模块。旧的 `python -m modules.retargeting.gaia_sync` 入口仍可使用。

在 Hand_data 根目录运行：

```bash
# 仅校验轨迹、角度对应和单位，不打开窗口、不加载 SDK
python3 workflow/retargeting/fzmotion_gaia_sync.py --dry-run

# 虚拟手 + 动画演示，不连接硬件；演示的准备等待会缩短
python3 workflow/retargeting/fzmotion_gaia_sync.py --demo

# 实物：关闭原 notebook 中的 hand 连接后运行
python3 workflow/retargeting/fzmotion_gaia_sync.py

# 指定轨迹和串口（替换为实际端口）
python3 workflow/retargeting/fzmotion_gaia_sync.py \
  --output output/retargeting/20261116_161749_948858866_gaia_right_ako \
  --port /dev/ttyACM0 --home-wait 10

# 回零会动、轨迹不动：在正常实物流程中额外记录设备反馈
python3 workflow/retargeting/fzmotion_gaia_sync.py --port /dev/ttyACM0 --diagnostics
```

`--diagnostics` 在机械回零前后、LPF 配置后、使能等待后、软件回零前逐个同步读取 16 个电机的原始状态和关节角度，保存为 `events.jsonl` 的 `diagnostic` 事件，并写入 `hardware.log`。读取异常或空状态会显式记录；SDK 返回零角度本身不证明收到设备应答。诊断只增加准备/清理耗时，不在轨迹发送循环中查询，也不自动切换模式或重试使能。此参数仍执行正常的实物运动流程；`--dry-run` 和 `--demo` 不查询实物。

加 `--skip-home` 可跳过启动时的机械回零及等待。随后仍会使能并检查电机，回放后的软件回零与清理照常执行。

先绘制暂停的首帧，再连接右手、发送原厂家机械回零帧并固定等待 **10 秒**，随后配置 LPF 并等待 0.5 秒，再逐个使能 1–16 号电机。每次等待该命令发送返回，相邻命令间隔 80 ms，全部发送后等待 3 秒再检查状态。启动时实物可以因厂家回零指令产生动作，动画此时保持暂停，Python 尚未发送保存的轨迹。随后逐个读取 16 个电机的实际状态，全部在线、无故障且处于随包设备指南中已验证的 `fsm_state=7` 才发布 ready；未就绪或读取失败会明确报错、清理并保持动画暂停。检查结果写入 `motor_readiness` 事件。准备完成后，两边约定 0.5 秒后的同一 `time.monotonic()` 起点，自动开始；准备等待和状态检查不计入原始 **11.566059435 秒**轨迹时长。无需再运行原 notebook 的连接、回零、发送单元格，两个程序不能同时占用串口。

动画两栏和时间滑块都由硬件进程最后确认的发送帧推进；没有新发送消息时保持原位，本地时钟只显示经过时间。实物模式必须等 SDK 后台命令执行结束、AB/AC 两个底层位置帧均发送返回后才发布 frame；这仍是主机发送确认，不是电机到位确认。发送保持 `speed=1, use_broadcast=True`；无效帧不发新指令，落后时跳过已过时指令，不积累相对延时。同步窗口禁用原 Play/Seek/Speed 和逐帧快捷键，防止仅改变动画。关闭窗口或 Ctrl-C 请求停止，硬件进程执行软件回零、等待 2 秒、下使能、关闭。机械回零进行中取消时，会先等本次固定机械回零等待结束，再软件回零；期间不启动轨迹。正常结束的窗口会保留最终姿态并标明硬件已关闭。

同步窗口使用静态背景缓存和运动部分重绘，并仅为显示简化网格细分；Gaia 运动学、目标关节角和硬件发送时序不变。旋转视角或调整窗口大小时会重建背景。界面按新帧/阶段刷新，避免重复整窗绘图造成机械手先动、画面落后。`events.jsonl` 中的 `display` 事件记录 `render_ms` 和 `command_age_s`，分别用于检查绘制耗时与画面关节姿态对应指令的时间差；它们不代表电机位置反馈或显示器实际呈现时间。hardware_tx 事件额外记录底层原始帧、所属阶段及实际发送时间；frame 明确区分 transport_confirmed 和 device_confirmed。

动画环境使用 `mimic`，实物硬件进程使用 `config/runtime.json` 的 `hand` 环境（当前为 `/home/dx/anaconda3/envs/GaiaHand/bin/python`）；`--python`、`--hardware-python` 可分别覆盖解释器。启动前以及 `--dry-run` 会通过模块发现检查 HandSDK 是否存在，不导入 SDK、不连接设备；错误会直接出现在终端。虚拟手演示仍可使用不安装 HandSDK 的 `capture` 环境。`--start-delay` 支持 0.2–5 秒；`--home-wait` 为有限正数。`--demo --headless` 可无窗口检验完整进程通信，但实物模式必须使用交互绘图后端。

每次运行在 `output/retargeting/sync_runs/<时间>/` 新建 `events.jsonl`、`hardware.log`、`result.json`，记录共同起点、成功发送的索引/帧号/时间、终态与清理失败。`--log-dir` 指定的新目录须不存在，且不能在原始录制或轨迹目录内。若失败，先查看这三个文件；未响应进程在超时终止时会明确记录回零/下使能未确认。

终端会显示机械回零、使能、状态核验、轨迹发送和清理阶段。停止请求在 `cancel_requested` 事件和最终 `cancel_reason` 中保留首次来源，例如 `animation_window_closed`、`animation_cleanup`、`keyboard_interrupt` 或 `coordinator_shutdown`；工作进程也区分收到停止请求与控制连接断开，避免把所有停止都解释为用户关闭窗口。

连接前会拒绝带有待发命令的 SDK 实例，并禁止准备/回零/等待起点阶段下发普通位置目标。连接后仅在链路空闲时清空接收缓冲区和应答队列；这不清除固件保存的目标，也不清除控制器队列。回零、使能、轨迹和清理之间有 SDK 发送屏障，后台发送异常或等待超时会显式停止；下使能指令发送返回后才关闭连接。

机械回零使用固定等待，SDK 没有提供回零完成确认；成功发送消息也不等于电机已到达目标位置。本程序同步指令时间与显示姿态，未测量电机实际运动延迟，也不进行闭环位置跟踪。

## 给 RM65＋Gaia Notebook 选择录制数据

先离线生成相对手腕和 AKO 手指输入，例如：

```bash
python3 workflow/retargeting/prepare_rm65_replay.py \
  --session output/combined/20261130_224633_422754242 \
  --start 33.99 --end 68 --unit mm --hand-name RightHandSys1 --fps 100
```

输出 `output/retargeting/20261130_224633_422754242_rm65_gaia_33.99-68/`，其中
`recording.json` 记录原始数据、相对手腕、手指轨迹的路径和校验和，及刚体 ID、标记点 ID 和时间区间。
手腕位置是相对录制 `Rigid1` 的毫米坐标，手指轨迹保留原文件 `source_indices` 和原时间，不把 33.99 秒重新归零。
采样包含区间两侧邻点；所选范围内任一输入或 AKO 帧无效时，不生成供规划选择的清单。

在 `RMRobotProject/workflow/rm65_gaia_hardware_replay.ipynb` 配置 `RECORDING_FILE` 为这份清单，
`RECORD_START, RECORD_END = 33.99, 68.0`；规划会在连接设备前校验来源和时间。
`CALIBRATION` 选择与当前现场动捕系匹配的实测标定。录制的相对动作通过当前现场刚体位姿映射到基座系。
准备数据本身只读文件，不连接或控制设备；Notebook 内的设备初始化和执行单元仍须按原流程逐个运行。
