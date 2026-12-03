# 动捕数据 → Gaia 右手重定向与执行

本文整理当前工程从 FZMotion 采集动捕、生成 Gaia AKO 轨迹，到动画回放和机械手执行的完整流程。

所有命令在项目根目录运行：

```bash
cd /home/dx/文档/Hand_Motion/Hand_data
```

入口会按 `config/runtime.json` 选择解释器：采集/动捕展示使用 `capture`/`display` 环境，AKO 和同步动画使用 `mimic` 环境，实机通信使用 `hand` 环境。不必手工把这些环境合并。

## 1. 输入、输出和程序分工

```text
FZMotion 右手骨架与散点
    ↓ workflow/capture/mocap.py
动捕会话：mocap_raw.jsonl + metadata.json
    ↓ workflow/retargeting/fzmotion_gaia_ako.py
Gaia 轨迹：trajectory.npz + manifest.json
    ├─ fzmotion_gaia_ako.py --replay：查看重定向动画
    └─ fzmotion_gaia_sync.py：校验、虚拟演示或实机同步执行
```

| 用途 | 程序 | 输入 |
| --- | --- | --- |
| 采集动捕 | `workflow/capture/mocap.py` | FZMotion 网络传输 |
| 回放原始动捕 | `workflow/display/mocap.py` | 动捕会话目录 |
| 生成 Gaia AKO 轨迹 | `workflow/retargeting/fzmotion_gaia_ako.py` | 动捕会话目录 |
| 回放 Gaia AKO 动画 | `workflow/retargeting/fzmotion_gaia_ako.py --replay` | 已生成的 AKO 轨迹目录 |
| Gaia 实机与动画同步 | `workflow/retargeting/fzmotion_gaia_sync.py` | 已生成的 AKO 轨迹目录 |
| 七方法比较 | `workflow/retargeting/fzmotion_gaia_compare.py` | 动捕会话目录，或已生成的比较目录 |

本文使用最近一次动捕会话作为示例：

```text
动捕会话：output/mocap/20261127_214744_906173432
右手名称：RightHandSys1
AKO 输出：output/retargeting/20261127_214744_906173432_gaia_right_ako
```

换一段录制时，需要同时更换动捕会话路径、AKO 输出路径，并核对右手资产名。`RightHandSys1` 不是所有录制都相同。

## 2. 在 FZMotion 中准备并采集

1. 创建右手灵巧手资产，确认五指和手腕跟踪正常，尤其注意拇指遮挡和标记点丢失。
2. 在传输面板选择实际网络地址，开启独立散点和自定义骨骼（灵巧手）传输；需要记录刚体时，同时开启刚体传输。
3. 核对位置单位、骨架相对/绝对坐标模式、向上轴，再开始传输。

只开启散点、没有右手骨架时，不能直接执行本流程的 AKO 右手重定向。

最简采集命令：

```bash
python3 workflow/capture/mocap.py \
  --mocap-host 169.254.51.77
```

如果已经确认 FZMotion 使用 **毫米、相对骨架坐标、Y-up**，建议明确记录这些设置：

```bash
python3 workflow/capture/mocap.py \
  --mocap-host 169.254.51.77 \
  --coordinate-unit mm \
  --skeleton-space local \
  --up-axis Y
```

这些参数只记录设置，不会远程修改 FZMotion，也不会转换原始数值。绝对坐标使用 `--skeleton-space world`；单位和向上轴也应与实际设置一致，不确定时不要猜测。

按 `Ctrl+C` 停止采集并保存。也可以添加 `--duration 20`，录制 20 秒后自动停止。默认 SDK 端口为 `6868`，需要修改时使用 `--sdk-port`。

终端会打印本次输出目录，例如：

```text
输出目录：.../output/mocap/20261127_214744_906173432
```

后续传入这个具体会话目录，不能只传 `output/mocap/`。完整刚体和骨架数据保存在 `mocap_raw.jsonl`；`paired.csv` 不包含完整骨架姿态。

## 3. 回放并检查原始动捕

回放已经录好的会话，不需要连接机械手或继续运行 FZMotion：

```bash
python3 workflow/display/mocap.py \
  --input output/mocap/20261127_214744_906173432 \
  --skeleton-space local
```

这里使用 `local`，是因为本次会话的有效右手姿态已经通过同帧具名散点验证为局部坐标。其他录制需要重新核对。

窗口支持空格播放/暂停、左右键逐帧、拖动时间轴和鼠标旋转视角。检查是否有手部骨架、是否存在明显缺指或长时间丢点。

检查文件内的资产名、帧数和单位声明：

```bash
python3 workflow/retargeting/fzmotion_gaia_ako.py \
  --session output/mocap/20261127_214744_906173432 \
  --inspect
```

`--inspect` 输出资产和元数据，不等于所有帧均满足重定向要求。原始动捕能回放，也不一定具有完整的有效手部观测。

本次会话有 5786 帧、约 18.660 秒，右手名称为 `RightHandSys1`。按位置单位为 mm 检查，5731 帧满足手部提取要求，其余 55 帧缺少有效拇指节点。元数据没有记录单位，因此仍需确认 FZMotion 的实际单位。

## 4. 生成 Gaia AKO 重定向轨迹

**先确认位置单位为 mm，再运行下面的示例。** 如果实际单位为 cm 或 m，相应修改 `--unit`。

```bash
python3 workflow/retargeting/fzmotion_gaia_ako.py \
  --session output/mocap/20261127_214744_906173432 \
  --hand-name RightHandSys1 \
  --unit mm \
  --skeleton-space local \
  --fps 20 \
  --output output/retargeting/20261127_214744_906173432_gaia_right_ako
```

参数含义：

| 参数 | 含义 |
| --- | --- |
| `--session` | 含 `mocap_raw.jsonl` 的动捕会话目录 |
| `--hand-name` | 文件内实际的右手资产名；程序默认是 `RightHandSys0`，本次必须指定 `RightHandSys1` |
| `--unit` | 原始位置单位，支持 `mm`、`cm`、`m` |
| `--skeleton-space` | 本次使用已验证的 `local`；其他录制可以省略，让程序尝试按散点验证，无法验证时会报错 |
| `--fps` | 目标采样频率，默认约 20 Hz，不是动画倍速 |
| `--output` | 新建的 Gaia AKO 结果目录 |

等待计算完成，终端会显示输出路径、有效帧数量和误差信息。输出通常包含：

```text
20261127_214744_906173432_gaia_right_ako/
├── manifest.json          # 来源、单位、尺度、关节名称、有效状态和误差统计
├── trajectory.npz         # 时间、源帧号、有效状态、16 个主动变量及 20 个关节角等
├── gaia_right.csv         # 具名关节角与状态
├── human_keypoints.pkl    # 有效帧的人手关键点
├── gaia_right.pkl         # 有效帧的 Gaia 轨迹
└── model/                 # Gaia 运动学模型
```

**只有生成了 `manifest.json` 和 `trajectory.npz`，才能把该目录交给同步执行程序。** 无效观测和求解失败帧会保留无效状态，不会被补造成有效角度。

输出目录必须尚不存在。已有结果使用 `--replay`；重新拟合时换一个新目录，例如在目录名后加 `_v2`。可加 `--max-frames 10` 做短片段试算，但试算输出只包含该短片段，完整计算需要另选新目录。

## 5. 回放重定向动画

查看已经生成的 AKO 结果，不重新求解、不连接机械手：

```bash
python3 workflow/retargeting/fzmotion_gaia_ako.py \
  --replay \
  --output output/retargeting/20261127_214744_906173432_gaia_right_ako
```

左侧为对齐/缩放后的人手，右侧为 Gaia 模型与目标。默认初始暂停，支持播放、逐帧、时间滑块和倍速。

只导出静态 PNG：

```bash
python3 workflow/retargeting/fzmotion_gaia_ako.py \
  --replay \
  --output output/retargeting/20261127_214744_906173432_gaia_right_ako \
  --save-preview output/retargeting/20261127_214744_906173432_gaia_right_ako/preview.png
```

## 6. 校验轨迹和虚拟同步演示

仅校验轨迹、关节对应、限位及 SDK 模块是否可发现；不连接机械手：

```bash
python3 workflow/retargeting/fzmotion_gaia_sync.py \
  --output output/retargeting/20261127_214744_906173432_gaia_right_ako \
  --dry-run
```

必须实际带上 `--dry-run`。终端里的 `# 检查轨迹，不连接机械手` 只是注释，不能代替参数。省略 `--dry-run`、也不带 `--demo` 时，将进入实机流程。

检查输出中的 `valid_frames`、`duration_s`、关节角范围、`sdk_available` 和 `hardware_connected`。`hardware_connected: false` 表示本次检查没有连接设备；离线校验通过不代表电机已经使能或能正常运动。

使用虚拟手与动画检查同步流程：

```bash
python3 workflow/retargeting/fzmotion_gaia_sync.py \
  --output output/retargeting/20261127_214744_906173432_gaia_right_ako \
  --demo
```

## 7. Gaia 实机执行

实机模式读取已经生成的 AKO 轨迹。先关闭其他占用 Gaia 串口的程序或 notebook 连接。

本次希望跳过启动机械回零时，运行：

```bash
python3 workflow/retargeting/fzmotion_gaia_sync.py \
  --output output/retargeting/20261127_214744_906173432_gaia_right_ako \
  --skip-home
```

需要启动机械回零时，去掉 `--skip-home`。默认发送机械回零指令后固定等待 10 秒，可用 `--home-wait` 指定等待秒数；这不是设备返回的回零完成确认。

默认自动检测右手串口。检测不到时，添加 `--port /dev/ttyACM0`，其中端口路径必须替换为实际值。

`--skip-home` **只跳过启动时的机械回零和等待**。程序仍会配置 LPF、逐个使能电机、检查电机就绪状态。正常结束、报错或取消后，清理流程仍会尝试软件回零、下使能和关闭连接；目前没有取消退出软件回零的命令行开关。

准备通过后，动画跟随已确认发送的轨迹帧推进。发送确认表示主机发送完成，不代表电机已经到达目标位置。关闭窗口或按 `Ctrl+C` 会请求停止并执行清理。

## 8. 查看运行日志

同步运行会另外新建日志目录，终端会打印实际路径：

```text
output/retargeting/sync_runs/运行时间/
├── events.jsonl   # 运行阶段、发送帧、电机状态与动画进度等
├── hardware.log   # 硬件进程、SDK 信息和异常
└── result.json    # 最终状态、错误与清理结果
```

同步程序的 `--output` 是**读取的轨迹目录**，不是日志目录。可以通过 `--log-dir` 指定一个不存在的新日志目录，但不能放在原始动捕或轨迹目录内部。`--dry-run` 不创建同步运行日志目录。

## 9. 常见报错

| 现象 | 原因或处理方式 |
| --- | --- |
| 找不到 `manifest.json` | AKO 轨迹还没有生成成功，或同步程序传错了目录。先完成第 4 步，不能把原始动捕目录直接交给同步程序。 |
| 找不到 `RightHandSys0` | 默认资产名与录制不一致。先 `--inspect`，本次使用 `--hand-name RightHandSys1`。 |
| 单位为 `unknown` | 核对 FZMotion 的位置单位，再传入 `--unit mm/cm/m`；不要只凭数值大小猜测。 |
| 没有有效右手帧 / 没有可用于比较的有效右手观测 | 检查骨架类型、资产名和各手指置信度。缺少拇指观测也会使整只手无法用于当前完整手重定向。 |
| 输出目录已存在 | 查看已有结果用 `--replay`；重新计算换一个新目录，不覆盖旧结果。 |
| 回放前电机未就绪 | 查看 `motor_readiness` 事件和 `hardware.log`。当前实现要求电机在线、`error_code=0` 且 `fsm_state=7`；反馈为 0 时会停止。离线 `--dry-run` 无法解决该问题，`--skip-home` 也不会跳过状态检查。 |
| `Glyph ... missing from font(s)` | 中文字体缺失，属于显示问题；与电机就绪失败分开排查。 |

历史实机日志曾出现 16 个电机在线、无错误码，但全部反馈 `fsm_state=0`，因此没有启动轨迹。仅凭这段日志还不能确定是使能未生效，还是该固件状态定义与程序不一致；需结合厂家工具/示例的运行结果和固件说明核对，不能把离线校验通过当作实机故障已经解决。

## 10. 可选：七种方法比较

七方法比较独立于单方法 AKO 轨迹生成；它读取动捕会话，只做离线比较，不控制机械手。

```bash
python3 workflow/retargeting/fzmotion_gaia_compare.py \
  --session output/mocap/20261127_214744_906173432 \
  --hand-name RightHandSys1 \
  --unit mm \
  --skeleton-space local \
  --output output/retargeting/20261127_214744_906173432_gaia_comparison \
  --show --no-render
```

`--show` 打开动捕骨架和七种重定向方法的 2×4 窗口；`--no-render` 跳过 MP4 导出，仍输出 `comparison.png`。需要视频时去掉 `--no-render`，默认保存为输出目录中的 `comparison.mp4`。

已有比较结果可直接导出视频，不重新求解：

```bash
python3 workflow/retargeting/fzmotion_gaia_compare.py \
  --replay \
  --output output/retargeting/20261127_214744_906173432_gaia_comparison
```

七方法比较目录不能直接作为 `fzmotion_gaia_sync.py` 的输入；实机流程使用第 4 步生成的单方法 AKO 目录。

## 11. 如果拿到的是 `.fmdata` 文件

已验证的 Motar 刚体/灵巧手布局，可以先转换成上述动捕会话格式：

```bash
python3 workflow/data/convert_fmdata.py \
  --input "workflow/data/Data 2026-11-27 20-58-07.fmdata" \
  --output output/mocap/20261127_205807_fmdata_new
```

然后按第 3 步检查转换会话，再将其路径作为 AKO 的 `--session`。转换输出目录也必须尚不存在。转换器只支持已验证布局，详细范围见 [动捕离线展示说明](../workflow/display/README.md#fmdata-转换为动捕会话)。

注意：上述 20:58 的样例文件虽然能转换并回放散点、刚体及部分手部骨架，但整段缺少有效拇指观测，不能直接完成当前严格要求完整手观测的重定向。格式转换不会自动补出缺失观测。

## 相关说明

- [采集参数与数据文件](../workflow/capture/README.md)
- [原始动捕回放](../workflow/display/README.md)
- [AKO、七方法比较及同步执行参数](../workflow/retargeting/README.md)
- [数据格式](data_formats.md)
