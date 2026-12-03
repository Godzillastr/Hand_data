# Hand_data：采集、动作处理与离线展示

本工程将动捕采集、手套采集、MANO 动作处理和重定向算法分成独立模块，使用 `workflow/` 中的脚本运行。回放读取已保存的数据；采集时可同时显示实时触觉。

## 从这里开始

在本目录执行命令；也可从其他目录通过入口的绝对路径运行。入口会自动选择 `config/runtime.json` 配置的 Python 环境，不需要将原有环境合并。

```bash
cd /home/dx/文档/Hand_Motion/Hand_data

# 单独采集动捕：先在 FZMotion 中开启所需的散点、刚体、自定义骨骼（灵巧手）传输
python3 workflow/capture/mocap.py \
  --mocap-host 169.254.51.77

# 单独采集手套触觉：先开启手套 TG629-L
python3 workflow/capture/glove.py \
  --name TG629-L

# 联合采集：同时记录手套 45 路触觉 ADC 和动捕小球位置
python3 workflow/capture/combined.py \
  --name TG629-L \
  --mocap-host 169.254.51.77

# 同时录制与实时触觉显示（当前右手手套）
python3 workflow/display/glove_mocap_replay.py --live \
  --name TG124-R --mocap-host 169.254.51.77 \
  --skeleton-space local --vmax 500

# 单独回放动捕：读取上面单独采集的动捕会话
python3 workflow/display/mocap.py \
  --input output/mocap/时间戳目录

# 单独回放触觉：五组 3×3 热力图与平均 ADC 曲线
python3 workflow/display/tactile.py \
  --input output/glove/时间戳目录 \
  --vmax 500

# 联合回放：沿用原 glove_mocap_replay.py 的小球和触觉双窗口
python3 workflow/display/glove_mocap_replay.py \
  --input output/combined/时间戳目录

# 图片身体关键点标注：输出带 33 点骨架的图片
python3 workflow/vision/pose_image.py \
  --input 图片路径
```

采集命令按需选择一种运行，按 `Ctrl+C` 停止并保存；也可加 `--duration 30` 录制 30 秒。
单独动捕、单独手套和联合采集分别保存到 `output/mocap/`、`output/glove/`、`output/combined/` 下的新时间戳目录。
蓝牙名称和动捕 IP 按实际设备调整；SDK 端口默认为 `6868`。采集详情见 [采集工作流](workflow/capture/README.md)。

从动捕采集到 Gaia 重定向、动画回放及实机执行的完整步骤，见 [动捕到 Gaia 重定向操作流程](docs/动捕到Gaia重定向操作流程.md)。

回放示例中的 `时间戳目录` 是占位符，必须替换成实际生成的会话文件夹名，不能只填写 `output/mocap/`、`output/glove/` 或 `output/combined/`。
例如，单独触觉回放可用 `--input output/glove/20261116_110349_646877734`。
联合采集目录也可传给 `mocap.py` 或 `tactile.py`，分别查看其中一路数据。
采集参数 `--output` 指定保存位置，回放参数 `--input` 指定要读取的具体会话目录。

已有历史数据仍可回放，例如动捕使用 `--input "data/mocap/Data 2026-11-11 21-43-31.fmdata"`，
联合回放使用 `--input data/capture/combined/20261113_221935_549887303`。

2026-11-27 的 fmdata 已转换成包含散点、刚体和右手骨架的会话，可直接运行：

```bash
python3 workflow/display/mocap.py --input output/mocap/20261127_205807_fmdata
```

其他同布局文件的转换命令见 [离线展示说明](workflow/display/README.md#fmdata-转换为动捕会话)。

三个回放入口均支持空格播放/暂停、左右键逐帧、时间滑块和倍速。关闭窗口退出。
`--paused` 初始暂停，`--start 10` 从第 10 秒开始，`--speed 0.5` 半速；无桌面环境可用
`--save-preview output/previews/my_session` 只导出 PNG。展示不会对小球进行骨架重建，不把 ADC 标为力。

图片标注默认写入 `output/vision/<文件名>_pose.png`，检测不到人体时不生成图片；
参数与模型说明见 [图片标注工作流](workflow/vision/README.md)。

## 功能入口

| 任务 | 入口 | 说明 |
| --- | --- | --- |
| 动捕独立采集 | `workflow/capture/mocap.py` | FZMotion SDK 散点、刚体、骨架及灵巧手，不启动蓝牙 |
| 手套独立采集 | `workflow/capture/glove.py` | 逐帧保存 BLE 触觉，不启动动捕 |
| 联合采集 | `workflow/capture/combined.py` | 两路原始记录及接收时间配对 |
| MANO 文件处理 | `workflow/mano/process.py` | 已支持的动作 NPZ 生成几何数据 |
| 重定向 | `workflow/retargeting/run.py` | MANO Position，或已保存关键点的 Position/Vector/DexPilot |
| FZMotion 灵巧手 → Gaia | `workflow/retargeting/fzmotion_gaia.py` | 右手骨架 AKO 重定向、轨迹导出及离线对照回放 |
| 算法比较 | `workflow/retargeting/compare.py` | 现有 mimic 算法比较 |
| 图片身体关键点标注 | `workflow/vision/pose_image.py` | MediaPipe Pose，单张图片输出标注图 |
| 三种离线展示 | `workflow/display/` | 动捕、触觉、联合展示 |

完整命令与输入输出见 [workflow 导航](workflow/README.md)，论文介绍见 [reference 文献索引](reference/README.md)。

## 工程结构

```text
modules/       业务实现：mocap、glove、retargeting、mano、visualization、vision、common
workflow/      可运行脚本和分组使用说明
config/        资源与解释器位置
third_party/   第三方算法核心和上游代码
resources/     SDK、机器人资产、MANO 与 Pose 模型及迁移清单
data/          已有录制、动作样例和历史输入
notebooks/     原手部测试 Notebook
reference/     十篇已有参考文献及逐篇中文介绍
docs/          架构、数据格式、迁移映射与验证记录
tests/         统一业务层的兼容与行为测试
output/        新采集、处理、重定向结果及展示预览
```

第三方算法核心位于 `third_party/dex_retargeting/src/` 与 `third_party/mimic_retargeter_lab/`；机器人资产位于 `resources/robots/hands/`，SDK 资源位于 `resources/sdk/`，MANO 模型位于 `resources/mano/`，Pose Landmarker 模型位于 `resources/models/`。已有录制与动作样例位于 `data/`，Notebook 位于 `notebooks/hand_test.ipynb`。

`HandSDK/`、`hdx_tactile_glove-main/`、`dex-retargeting/` 已迁出并删除；此前删除的 `Hawor-project/` 与 `handtest/` 不再依赖。旧源码及嵌套 Git 状态归档于 `archives/legacy_sources_20261114.tar.gz`。历史结果位于 `output/archive/`，不作为新工作流的默认输出。历史文档位于 `docs/legacy/`，其中旧命令仅用于查阅，当前命令以本页和 `workflow/` 为准。

## 环境与数据

`config/runtime.json` 按采集、展示、重定向、MANO、mimic、图片标注分别配置解释器，可通过入口的 `--python` 临时覆盖。
采集/展示与 mimic 环境分别位于上一级 `Hand_Motion/.venvs/capture/` 和 `Hand_Motion/.venvs/mimic/`，
配置中通过 `../.venvs/` 引用；图片标注使用本机 `anaconda3/envs/pose_detect`（mediapipe Tasks API）。
代码、资源和数据均以本目录 `Hand_data/` 为基准。
解释器路径保留虚拟环境中的符号链接，不解析成基础 Python，避免丢失环境依赖。
文件参数的相对路径以调用命令时的目录为基准；配置中的资源路径以 Hand_data 根目录为基准。

旧录制已迁入 `data/capture/` 和 `data/mocap/`。新会话默认写入 `output/mocap/`、`output/glove/`、`output/combined/`，每次创建新目录。
重定向写入 `output/retargeting/`，图片标注写入 `output/vision/`。当前支持已有 MANO 动作 NPZ 的处理与重定向；
随 HaWoR 后端删除，原视频动作提取入口已移除，图片标注只处理单张静态图片。

FZMotion 右手灵巧手录制可直接使用 AKO：

```bash
python3 workflow/retargeting/fzmotion_gaia.py \
  --session output/combined/20261116_161749_948858866 --unit mm
```

此会话的毫米单位已由用户确认。已有结果请使用 `--replay --output output/retargeting/20261116_161749_948858866_gaia_right_ako`；重新拟合需要新的 `--output`，以免覆盖结果。完整参数、有效状态与标定说明见 [重定向工作流](workflow/retargeting/README.md#fzmotion-灵巧手--gaia-右手--ako)。

参见 [模块与依赖](modules/README.md)、[数据格式](docs/data_formats.md)、[迁移对照](docs/migration.md) 和 [验证记录](docs/validation.md)。
