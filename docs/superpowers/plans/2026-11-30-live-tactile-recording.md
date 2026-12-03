# 录制时实时展示触觉

**Goal:** 在联合回放入口增加 `--live` 模式，同时录制手套和动捕并显示五指触觉。

**Architecture:** 复用 `Capture` 的唯一 BLE 接收链路。采集运行在后台 asyncio 线程，Matplotlib 在主线程刷新最近一帧；录制队列保存全部帧，界面只保留一个最新样本。关闭窗口或 Ctrl+C 请求采集停止，等待接收器清理并排空录制队列后退出。原 `--input` 离线回放不变。

**Constraints:** 不连接或控制 Gaia 机械手；使用本次会话的 BLE 手套 TG124-R。按用户最新修正的顺序显示拇指、食指、中指、无名指、小指。新录制写入新会话，不覆盖已有文件。

## Tasks

- [x] 新建 `tests/test_live_tactile_capture.py`，先验证界面丢弃中间显示帧时原始记录仍完整、窗口停止请求能排空清理阶段的通知、demo 线程结束后界面可正常退出、接收失败能向主线程返回。
- [x] 新建 `modules/visualization/capture_tactile.py`：线程安全的最新样本缓冲、实时触觉控制器及 Tk 主线程生命周期；复用 `FingertipArrays`，保留 30 秒平均 ADC 曲线。
- [x] 扩展 `modules/common/capture.py`：可选实时缓冲和外部停止请求，新增 `--live-tactile`、`--vmax`、`--history-seconds`、`--fps`；未启用时保持无绘图依赖。
- [x] 扩展 `workflow/display/_entry.py`：仅联合入口的 `--live` 转发联合采集并启用触觉窗口；拒绝同时指定离线输入。帮助中展示两种模式。
- [x] 统一实时触觉图的手指顺序和图例；更新采集、展示及根 README 的命令。
- [x] 运行新测试及既有采集/回放/实时触觉回归；用 demo 和 Agg 导出实时触觉预览，检查五指名称、通道和曲线；检查旧会话的回放导出仍可用。

## Verification

30 项测试通过：新增实时录制/退出/错误传播/入口测试 7 项，采集与离线展示 7 项，既有实时触觉图 5 项，联合回放 5 项，协议/配对与无设备模拟采集 6 项。

通过原入口 `--live --demo` 及临时 Agg 验证适配器运行 2 秒，保存 240 触觉帧、200 动捕帧和 240 配对记录；界面刷新 9 次。预览 `/tmp/hand_live_capture_preview.png` 已检查。原会话 `20261130_221306_729420521` 的 7972 帧仍可正常导出双窗口预览。

实时入口通过 `workflow/_runner.py` 的可选 `wait_on_interrupt` 等待子进程清理，避免 `subprocess.call` 在 Ctrl+C 的短暂等待后杀死仍在写盘的进程。真实独立进程组信号测试确认持续 450 ms 的退出清理完成后才返回。

独立代码审查发现 Tk 回调会吞掉 KeyboardInterrupt。新增临时 SIGINT 处理器仅设置布尔标记，由界面定时器请求停止；处理器保持到工作线程退出后才恢复。使用实际 `tkinter.CallWrapper` 和绘图期间的 `signal.raise_signal` 先复现失败，再确认退出阶段延迟 350 ms 到达的最后一帧仍保存。

验证未连接真实蓝牙、FZMotion 或机械手；Tk 桌面后端依赖可导入，GUI 数据刷新与生命周期用 Agg 验证。
