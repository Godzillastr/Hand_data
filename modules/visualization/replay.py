"""Offline tactile and mocap plots, without device imports."""
import argparse
import colorsys
import math
from pathlib import Path
import numpy as np
from modules.common.paths import ROOT, COMBINED_DATA_ROOT
from modules.common.recordings import *
from modules.common.timeline import Playback
from modules.mocap.geometry import recording_limits
from modules.visualization.mocap_assets import draw_assets
PROJECT_ROOT = ROOT
TACTILE_FINGERS = ("拇指", "食指", "中指", "无名指", "小指")

def configure_fonts(plt):
    from matplotlib import font_manager

    available = {font.name for font in font_manager.fontManager.ttflist}
    preferred = ("Noto Sans CJK SC", "Noto Sans CJK JP", "WenQuanYi Micro Hei",
                 "Microsoft YaHei", "SimHei", "DejaVu Sans")
    plt.rcParams["font.sans-serif"] = [name for name in preferred if name in available]
    plt.rcParams["axes.unicode_minus"] = False

class ReplayWindows:
    def __init__(self, plt, recording, speed=1.0, fps=20, vmax=None, view="combined", skeleton_space=None,
                 hide_markers=False):
        from matplotlib.widgets import Button, Slider

        if view not in ("combined", "mocap", "tactile"):
            raise ValueError("未知展示模式")
        self.view = view
        self.hide_markers = hide_markers
        self.skeleton_space = skeleton_space or recording.metadata.get("skeleton_space", "unknown")
        if self.skeleton_space not in ("unknown", "world", "local"):
            raise ValueError("骨架坐标模式需要 world、local 或 unknown")
        configure_fonts(plt)
        self.plt, self.recording = plt, recording
        self.clock = Playback(recording, speed)
        self.closed = False
        self._changing_slider = False
        self._last_state = None
        self._shown_index = -1
        self.scatter = None
        self.asset_artists, self.asset_warnings = [], []
        self.colors = {}
        self.images, self.value_labels = [], []
        maximum = max(float(frame.adc.max()) for frame in recording.frames) if view != "mocap" else 1.0
        vmax = max(1.0, maximum) if vmax is None else float(vmax)
        if not math.isfinite(vmax) or vmax <= 0:
            raise ValueError("ADC 颜色上限必须大于零且有限")

        self.mocap_figure = plt.figure(figsize=(7.6, 6.8), facecolor="#f4f7fb") if view != "tactile" else None
        self.tactile_figure = plt.figure(figsize=(7.6, 8.4 if view == "tactile" else 6.8), facecolor="#f4f7fb") if view != "mocap" else None
        self.figures = tuple(f for f in (self.mocap_figure, self.tactile_figure) if f is not None)
        control_figure = self.figures[0]
        if self.mocap_figure is not None:
            self.mocap_figure.canvas.manager.set_window_title("动捕资产 · 已采集数据回放")
            heading = "刚体 · 灵巧手回放" if hide_markers else "散点 · 刚体 · 灵巧手回放"
            self.mocap_figure.text(0.07, 0.95, heading, fontsize=17, weight="bold", color="#18304b")
            self.mocap_status = self.mocap_figure.text(0.07, 0.925, "", fontsize=9, color="#52647e", va="top")
            source_kind = "模拟记录" if recording.metadata.get("mode") == "demo" else "已采集记录"
            self.mocap_figure.text(0.07, 0.825, f"{source_kind} · {recording.path.parent.name}", fontsize=9, color="#52647e")
            self.axes3d = self.mocap_figure.add_axes((0.04, 0.29, 0.88, 0.54), projection="3d")
            self.axes3d.set_facecolor("#f4f7fb")
            unit = recording.metadata.get("coordinate_unit", "unknown")
            unit = "原始单位" if unit == "unknown" else unit
            low, high = (recording_limits(recording.frames, self.skeleton_space, include_markers=not hide_markers)
                         if skeleton_space or hide_markers else recording.limits)
            self.rigid_axis_length = float((high - low).max()) * 0.06
            for dim, set_limit, set_label in zip(range(3),
                    (self.axes3d.set_xlim, self.axes3d.set_ylim, self.axes3d.set_zlim),
                    (self.axes3d.set_xlabel, self.axes3d.set_ylabel, self.axes3d.set_zlabel)):
                set_limit(low[dim], high[dim])
                set_label(f"{'XYZ'[dim]} ({unit})", fontsize=9, labelpad=5)
            self.axes3d.set_autoscale_on(False)
            self.axes3d.set_box_aspect((1, 1, 1))
            up = str(recording.metadata.get("up_axis", "unknown")).lower()
            self.axes3d.view_init(elev=22, azim=-55, vertical_axis=up if up in ("y", "z") else "z")
            self.axes3d.tick_params(labelsize=8)
            self.mocap_figure.text(0.07, 0.215, "鼠标旋转视角；刚体 RGB=XYZ 轴；低置信度关节及未匹配帧不保留旧位置", fontsize=8, color="#52647e")

        self.buttons = []
        for title, left, callback in (
            ("上一帧", 0.07, lambda event: self.step(-1)),
            ("播放", 0.24, self.toggle),
            ("下一帧", 0.41, lambda event: self.step(1)),
            ("减速", 0.60, lambda event: self.change_speed(0.5)),
            ("加速", 0.77, lambda event: self.change_speed(2)),
        ):
            button = Button(control_figure.add_axes((left, 0.13, 0.13, 0.045)), title,
                            color="#e6ecf4", hovercolor="#d5e2f2")
            button.on_clicked(callback)
            self.buttons.append(button)
        self.slider = Slider(control_figure.add_axes((0.14, 0.055, 0.72, 0.028)),
                             "时间", 0.0, max(recording.duration, 1e-9), valinit=0, valfmt="%.2f s")
        self.slider.on_changed(self.seek)

        if self.tactile_figure is not None:
            self.tactile_figure.canvas.manager.set_window_title("触觉 ADC · 已采集数据回放")
            self.tactile_figure.text(0.07, 0.95, "触觉阵列 · 原始 ADC", fontsize=17, weight="bold", color="#18304b")
            self.tactile_status = self.tactile_figure.text(0.07, 0.90, "", fontsize=9, color="#52647e")
            grid = self.tactile_figure.add_gridspec(2, 3, left=0.07, right=0.95,
                                                   top=0.85, bottom=0.48 if view == "tactile" else 0.35, wspace=0.40, hspace=0.60)
            for index, finger in enumerate(TACTILE_FINGERS):
                ax = self.tactile_figure.add_subplot(grid[index // 3, index % 3])
                image = ax.imshow(np.zeros((3, 3)), cmap="YlOrRd", vmin=0, vmax=vmax,
                                  origin="upper", interpolation="nearest")
                self.images.append(image)
                ax.set_title(f"{finger} · CH {index * 9 + 1:02d}–{index * 9 + 9:02d}", fontsize=10, pad=8)
                ax.set_xticks([])
                ax.set_yticks([])
                ax.set_xticks(np.arange(-0.5, 3, 1), minor=True)
                ax.set_yticks(np.arange(-0.5, 3, 1), minor=True)
                ax.tick_params(which="minor", length=0)
                ax.grid(which="minor", color="white", linewidth=2)
                self.value_labels.append([ax.text(col, row, "", ha="center", va="center", fontsize=10)
                                          for row in range(3) for col in range(3)])
            info = self.tactile_figure.add_subplot(grid[1, 2])
            info.axis("off")
            self.tactile_summary = info.text(0, 0.95, "", va="top", fontsize=10, color="#18304b")
            self.tactile_figure.colorbar(self.images[0], cax=info.inset_axes((0, 0.10, 0.95, 0.12)),
                                        orientation="horizontal").ax.tick_params(labelsize=8)
            self.trend_axes = self.tactile_figure.add_axes((0.10, 0.25, 0.83, 0.12) if view == "tactile" else (0.10, 0.11, 0.83, 0.16))
            for i, finger in enumerate(TACTILE_FINGERS):
                self.trend_axes.plot(recording.times, recording.means[:, i], label=finger, linewidth=1)
            self.trend_axes.set_xlim(0, max(recording.duration, 0.01))
            self.trend_axes.set_ylabel("平均 ADC", fontsize=9)
            self.trend_axes.set_xlabel("回放时间 (s)", fontsize=9)
            self.trend_axes.tick_params(labelsize=8)
            self.trend_axes.grid(alpha=0.2)
            self.trend_axes.legend(fontsize=7, ncol=5, loc="lower center",
                                   bbox_to_anchor=(0.5, 1.01), frameon=False)
            self.cursor = self.trend_axes.axvline(0, color="#df4757", linewidth=1.5)
            self.tactile_figure.text(0.07, 0.025, "未做力标定，不换算为 N；阵列按通道分组，手指对应需实物确认", fontsize=8, color="#52647e")

        self.timer = control_figure.canvas.new_timer(interval=max(1, round(1000 / fps)))
        self.timer.add_callback(self.tick)
        for figure in self.figures:
            figure.canvas.mpl_connect("close_event", self.close)
            figure.canvas.mpl_connect("key_press_event", self.on_key)
        self.refresh()

    def refresh(self):
        state = (self.clock.index, self.clock.position, self.clock.playing, self.clock.speed)
        if state == self._last_state or self.closed:
            return
        self._last_state = state
        frame = self.recording.frames[self.clock.index]
        if self._shown_index != self.clock.index:
            self._shown_index = self.clock.index
            if self.scatter is not None:
                self.scatter.remove()
                self.scatter = None
            for artist in self.asset_artists:
                artist.remove()
            self.asset_artists, self.asset_warnings = [], []
            if frame.markers and not self.hide_markers and self.mocap_figure is not None:
                for marker in frame.markers:
                    self.colors.setdefault(marker["id"], colorsys.hsv_to_rgb((marker["id"] * 0.61803398875) % 1, 0.70, 0.85))
                xyz = np.asarray([[m[axis] for axis in ("x", "y", "z")] for m in frame.markers])
                self.scatter = self.axes3d.scatter(*xyz.T, s=25, depthshade=False,
                                                   c=[self.colors[m["id"]] for m in frame.markers],
                                                   edgecolors="white", linewidths=0.5)
            if self.mocap_figure is not None:
                self.asset_artists, self.asset_warnings = draw_assets(
                    self.axes3d, frame, self.skeleton_space, self.rigid_axis_length)
            if self.tactile_figure is not None:
                for index, values in enumerate(frame.adc.reshape(5, 3, 3)):
                    image = self.images[index]
                    image.set_data(values)
                    for label, value in zip(self.value_labels[index], values.flat):
                        label.set_text(f"{value:.0f}")
                        red, green, blue, _ = image.cmap(image.norm(value))
                        label.set_color("white" if 0.2126 * red + 0.7152 * green + 0.0722 * blue < 0.48 else "#18304b")
        status = "播放中" if self.clock.playing else "已暂停"
        timeline = f"{self.clock.position:.2f} / {self.recording.duration:.2f} s · 记录 {self.clock.index + 1}/{len(self.recording.frames)} · {self.clock.speed:g}×"
        hands = sum(s.get("type") == 1 for s in frame.custom_skeletons)
        marker_status = "散点已隐藏" if self.hide_markers else f"{len(frame.markers)} 颗小球"
        matching = (f"{marker_status} · {len(frame.rigid_bodies)} 个刚体 · {hands} 只灵巧手"
                    f" · 设置 {self.skeleton_space}" if frame.matched else "未匹配，无坐标")
        if self.mocap_figure is not None:
            warning = "\n" + "\n".join(self.asset_warnings[:2]) if self.asset_warnings else ""
            self.mocap_status.set_text(f"{status} · {timeline}\n{matching} · 源帧 {frame.mocap_frame_number if frame.matched else '—'}{warning}")
        if self.tactile_figure is not None:
            self.tactile_status.set_text(f"{status} · {timeline}")
            self.tactile_summary.set_text(f"45 路原始 ADC\n最大值 {frame.adc.max():.0f}\n平均值 {frame.adc.mean():.1f}\n颜色量程统一")
            self.cursor.set_xdata([self.clock.position, self.clock.position])
        self.buttons[1].label.set_text("暂停" if self.clock.playing else "播放")
        self._changing_slider = True
        try:
            self.slider.set_val(self.clock.position)
        finally:
            self._changing_slider = False
        for figure in self.figures:
            figure.canvas.draw_idle()

    def tick(self):
        if self.closed:
            return False
        self.clock.tick()
        self.refresh()
        return True

    def toggle(self, event=None):
        self.clock.pause() if self.clock.playing else self.clock.play()
        self.refresh()

    def seek(self, seconds):
        if not self._changing_slider:
            self.clock.seek(seconds)
            self.refresh()

    def step(self, offset):
        self.clock.step(offset)
        self.refresh()

    def change_speed(self, factor):
        self.clock.set_speed(max(0.125, min(8, self.clock.speed * factor)))
        self.refresh()

    def on_key(self, event):
        if event.key in (" ", "space"):
            self.toggle()
        elif event.key in ("left", "right"):
            self.step(-1 if event.key == "left" else 1)
        elif event.key == "home":
            self.seek(0)
        elif event.key in ("+", "=", "-"):
            self.change_speed(0.5 if event.key == "-" else 2)

    def position_windows(self):
        for index, figure in enumerate(self.figures):
            window = getattr(figure.canvas.manager, "window", None)
            if window is not None and hasattr(window, "wm_geometry"):
                width = max(500, min(900, (window.winfo_screenwidth() - 50) // 2))
                height = min(740, window.winfo_screenheight() - 100)
                window.wm_geometry(f"{width}x{height}+{10 + index * (width + 20)}+30")

    def close(self, event=None):
        if not self.closed:
            self.closed = True
            self.timer.stop()
            for figure in self.figures:
                self.plt.close(figure)

def positive_float(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("需要大于零的有限数值")
    return number

def main(argv=None, view="combined"):
    parser = argparse.ArgumentParser(description="回放已采集的散点、刚体、灵巧手与触觉 ADC，不连接设备")
    parser.add_argument("--session", "--input", dest="session", type=Path, help="会话目录或 paired.jsonl；默认最新的非空采集目录")
    parser.add_argument("--speed", type=positive_float, default=1, help="初始倍速，默认 1")
    parser.add_argument("--fps", type=positive_float, default=20, help="画面刷新率，默认 20；不改变记录的播放时长")
    parser.add_argument("--vmax", type=positive_float, help="ADC 颜色上限；默认整段记录的最大值")
    parser.add_argument("--paused", action="store_true", help="打开后暂停，手动点击播放")
    parser.add_argument("--hide-markers", action="store_true", help="隐藏独立散点，只显示刚体和骨架；保留散点用于坐标校验")
    parser.add_argument("--skeleton-space", choices=("world", "local"),
                        help="覆盖记录的骨架坐标模式：world=绝对，local=相对；不改原文件")
    parser.add_argument("--time", "--start", dest="time", type=float, default=0, help="从指定秒数开始查看，默认 0")
    parser.add_argument("--save-preview", type=Path, help="保存两个窗口的 PNG 预览，不打开桌面窗口")
    args = parser.parse_args(argv)
    if not math.isfinite(args.time) or args.time < 0:
        parser.error("--time 需要非负有限数值")
    windows = None
    try:
        source = (args.session or find_latest_session()).expanduser().resolve()
        if view == "combined" and (source.is_dir() or source.name == "paired.jsonl"):
            directory = source if source.is_dir() else source.parent
            paired = directory / "paired.jsonl"
            if not paired.is_file() or paired.stat().st_size == 0:
                available = {name: (directory / filename).is_file() and (directory / filename).stat().st_size > 0
                             for name, filename in (("mocap", "mocap_raw.jsonl"), ("tactile", "glove_raw.jsonl"))}
                if available["mocap"] and not available["tactile"]:
                    view, source = "mocap", directory
                    print("提示：没有配对记录，且未录到触觉数据；仅回放动捕，不显示触觉窗口。")
                elif available["tactile"] and not available["mocap"]:
                    view, source = "tactile", directory
                    print("提示：没有配对记录，且未录到动捕数据；仅回放触觉，不显示动捕窗口。")
                elif available["mocap"] and available["tactile"]:
                    raise ValueError("两路原始数据存在，但没有配对记录；请分别用 workflow/display/mocap.py 和 "
                                     "workflow/display/tactile.py 查看，不自动重新配对")
                else:
                    raise ValueError("没有配对记录，也没有可回放的动捕或触觉原始记录")
        loader = {"combined": load_recording, "tactile": load_tactile, "mocap": load_mocap}[view]
        recording = loader(source)
        if recording.metadata.get("capture_ok") is False:
            print(f"采集诊断：{recording.metadata.get('fatal_error') or '此次录制未通过完整性检查'}")
        import matplotlib
        matplotlib.use("Agg" if args.save_preview else "TkAgg")
        import matplotlib.pyplot as plt
        windows = ReplayWindows(plt, recording, args.speed, args.fps, args.vmax, view=view,
                                skeleton_space=args.skeleton_space, hide_markers=args.hide_markers)
        windows.clock.seek(args.time)
        windows.refresh()
        print(f"回放文件：{recording.path}\n记录：{len(recording.frames)} 帧，{recording.duration:.2f} 秒；只读回放，不连接设备。")
        for warning in windows.asset_warnings:
            print(f"显示提示：{warning}")
        if args.save_preview:
            windows.refresh()
            args.save_preview.mkdir(parents=True, exist_ok=True)
            for name, figure in (("mocap", windows.mocap_figure), ("tactile", windows.tactile_figure)):
                if figure is None:
                    continue
                output = args.save_preview / f"{name}.png"
                figure.savefig(output, dpi=150, facecolor=figure.get_facecolor())
                print(f"预览：{output.resolve()}")
        else:
            windows.position_windows()
            if not args.paused:
                windows.clock.play()
            windows.refresh()
            windows.timer.start()
            print("空格 播放/暂停；左右键 逐帧；拖动时间轴定位；+/- 倍速；关闭任一窗口退出。")
            plt.show()
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"回放失败：{exc}")
        return 1
    finally:
        if windows is not None:
            windows.close()

if __name__ == "__main__":
    raise SystemExit(main())
