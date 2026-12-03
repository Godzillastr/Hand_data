"""Offline numbered mocap marker viewer."""
import argparse

from dataclasses import dataclass

import csv

import hashlib

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import json

import math

from pathlib import Path

import struct

import sys

import time

import webbrowser

import numpy as np

FORMAT_VERSION = "V100R001C01B024"
SOFTWARE_VERSION = "Motar-3.1.0.1"
from modules.common.paths import MOCAP_DATA_ROOT
DEFAULT_FILE = MOCAP_DATA_ROOT / "Data 2026-11-11 21-43-31.fmdata"

from modules.mocap.fmdata import *

def browser_payload(recording, marker_ids, start=0, speed=1, refresh_hz=60):
    """Pack current-frame observations for browser-local playback, without images."""
    numbering = fixed_marker_numbers(recording)
    selected = [recording.tracks[i] for i in sorted(set(marker_ids))]
    indices = np.concatenate([t.frame_indices for t in selected])
    numbers = np.concatenate([np.full(len(t.frame_indices), numbering[t.marker_id], dtype="<u4") for t in selected])
    positions = np.concatenate([t.positions for t in selected])
    if not len(positions):
        raise FormatError("所选小球没有可回放的有效坐标，请查看滤波报告或选择其他小球")
    order = np.lexsort((numbers, indices))
    counts = np.bincount(indices, minlength=len(recording.times_s))
    offsets = np.concatenate(([0], np.cumsum(counts))).astype("<u4")
    positions = positions[order].astype("<f4")
    lower, upper = positions.min(axis=0), positions.max(axis=0)
    spans = np.maximum(upper - lower, 1)
    id_by_number = [None] * (len(numbering) + 1)
    for marker_id, number in numbering.items():
        id_by_number[number] = marker_id
    metadata = {
        "name": recording.path.name + (" · 已滤波" if recording.metadata.get("processed") else ""), "unit": recording.metadata["unit"],
        "frameRate": recording.metadata["frame_rate_hz"], "frameCount": len(recording.times_s),
        "firstFrame": int(recording.frame_numbers[0]), "observationCount": len(positions),
        "duration": recording.duration, "start": start, "speed": speed,
        "refreshHz": min(refresh_hz, 120), "idByNumber": id_by_number,
        "attributes": {str(numbering[i]): attrs for i, attrs in (
            (int(k), v) for k, v in recording.metadata.get("marker_attributes", {}).items()
        ) if i in numbering},
        "lower": (lower - spans * 0.07).tolist(), "upper": (upper + spans * 0.07).tolist(),
    }
    binary = b"".join((recording.times_s.astype("<f8").tobytes(), offsets.tobytes(),
                       numbers[order].astype("<u4").tobytes(), positions.tobytes()))
    return metadata, binary

def browser_server(metadata, binary, port=0):
    page = Path(__file__).with_name("fmdata_viewer.html").read_bytes()
    meta_json = json.dumps(metadata, ensure_ascii=False, allow_nan=False).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            resources = {
                "/": ("text/html; charset=utf-8", page),
                "/metadata.json": ("application/json; charset=utf-8", meta_json),
                "/frames.bin": ("application/octet-stream", binary),
            }
            if self.path not in resources:
                self.send_error(404)
                return
            content_type, body = resources[self.path]
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # A tab can close or reload during the initial transfer.

        def log_message(self, format, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)

def show_browser(recording, marker_ids, args):
    metadata, binary = browser_payload(recording, marker_ids, args.start, args.speed, args.refresh_hz)
    with browser_server(metadata, binary, args.port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"流畅回放地址：{url}", flush=True)
        print("浏览器直接绘制，拖动旋转、滚轮缩放、空格暂停。终端 Ctrl+C 退出。", flush=True)
        if not args.no_browser:
            try:
                webbrowser.open(url)
            except webbrowser.Error:
                print("请在浏览器中打开上面的地址。", flush=True)
        try:
            server.serve_forever(poll_interval=0.2)
        except KeyboardInterrupt:
            pass
    return 0

def make_label_layer(ax):
    """Place numbered labels in screen space on every draw, including rotation."""
    from matplotlib.artist import Artist
    from matplotlib.text import Annotation, Text
    from mpl_toolkits.mplot3d import proj3d

    class NumberLabel(Annotation):
        def set_position_3d(self, xyz):
            self.xyz = np.asarray(xyz)

        def get_position_3d(self):
            return self.xyz

    class LabelLayer(Artist):
        def __init__(self):
            super().__init__()
            self.labels = []
            self.set_zorder(20)

        def add_label(self):
            label = NumberLabel(
                "", xy=(0, 0), xytext=(8, 8), textcoords="offset points",
                ha="center", va="center", fontsize=7, weight="bold", color="#182c49",
                bbox=dict(boxstyle="round,pad=0.10", fc="white", ec="none", alpha=0.9),
                arrowprops=dict(arrowstyle="-", color="#788ba3", linewidth=0.6, shrinkA=3, shrinkB=4),
                annotation_clip=False,
            )
            label.set_figure(ax.figure)
            label.axes = ax
            self.labels.append(label)
            return label

        def draw(self, renderer):
            occupied = []
            projection = ax.get_proj()
            # Reserve the ball locations too, so text does not cover another ball.
            visible = [label for label in self.labels if label.get_visible()]
            from matplotlib.transforms import Bbox
            for label in visible:
                x, y, _ = proj3d.proj_transform(*label.xyz, projection)
                label.xy = (x, y)
                px, py = ax.transData.transform((x, y))
                occupied.append(Bbox.from_bounds(px - 5, py - 5, 10, 10))
            for label in visible:
                for radius in (12, 24, 36, 48, 60, 72, 84, 96):
                    placed = False
                    for angle in (45, 135, -45, -135, 90, 0, 180, -90):
                        radians = math.radians(angle)
                        label.set_position((radius * math.cos(radians), radius * math.sin(radians)))
                        label.update_positions(renderer)
                        bounds = Text.get_window_extent(label, renderer).padded(3)
                        if not any(bounds.overlaps(other) for other in occupied):
                            placed = True
                            break
                    if placed:
                        break
                occupied.append(bounds)
                label.draw(renderer)

    layer = LabelLayer()
    ax.add_artist(layer)
    return layer

class MarkerPlayer:
    def __init__(self, plt, recording, marker_ids, start=0, speed=1, refresh_hz=25, static=False):
        self.plt = plt
        self.recording = recording
        self.marker_ids = marker_ids
        self.marker_numbers = fixed_marker_numbers(recording)
        self.speed = speed
        self.position = min(start, recording.duration)
        self.anchor_position = self.position
        self.anchor_clock = time.perf_counter()
        self.paused = static
        self.artists = {}
        self.figure = plt.figure(figsize=(12.6, 8.2), facecolor="#f5f7fb")
        self.figure.canvas.manager.set_window_title("动捕小球 · 编号回放")
        self.ax = self.figure.add_axes((0.03, 0.18, 0.73, 0.68), projection="3d", facecolor="#f5f7fb")
        self.figure.text(0.06, 0.94, "动捕小球 · 固定编号", fontsize=21, weight="bold", color="#182c49")
        display_name = recording.path.name + (" · 已滤波" if recording.metadata.get("processed") else "")
        self.figure.text(0.06, 0.892, f"{display_name}  |  {recording.metadata['frame_rate_hz']} Hz  |  {recording.metadata['unit']}",
                         fontsize=10, color="#5a6e88")
        unit = recording.metadata["unit"]
        self.ax.set_xlabel(f"X ({unit})", labelpad=9)
        self.ax.set_ylabel(f"Y ({unit})", labelpad=9)
        self.ax.set_zlabel(f"Z ({unit})", labelpad=9)
        self.ax.tick_params(labelsize=8)
        self.ax.view_init(elev=24, azim=-62)
        self.ax.grid(True)
        positions = np.concatenate([recording.tracks[i].positions for i in marker_ids])
        if not len(positions):
            raise FormatError("所选小球没有可绘制的有效坐标")
        lower, upper = positions.min(axis=0), positions.max(axis=0)
        spans = np.maximum(upper - lower, 1)
        lower, upper = lower - spans * 0.07, upper + spans * 0.07
        self.ax.set_xlim(lower[0], upper[0])
        self.ax.set_ylim(lower[1], upper[1])
        self.ax.set_zlim(lower[2], upper[2])
        self.ax.set_box_aspect(np.maximum(upper - lower, (upper - lower).max() * 0.15))
        self.label_layer = make_label_layer(self.ax)
        self.details = self.figure.text(0.785, 0.79, "", fontsize=10, va="top", color="#334b6d", linespacing=1.65)
        self.figure.text(0.785, 0.625, "图中编号 → 原始 ID", fontsize=10, color="#334b6d")
        self.legend_texts = [self.figure.text(0.79, 0.595 - i * 0.016, "", fontsize=8.5) for i in range(28)]
        self.status = self.figure.text(0.06, 0.075, "", fontsize=10, color="#334b6d")
        self.figure.text(0.06, 0.035, "编号固定绑定原始 ID；缺失时保留编号，新 ID 使用新编号。同一文件重复运行保持一致。", fontsize=9, color="#6d7e96")
        self.colors = {marker_id: plt.colormaps["turbo"](((marker_id * 2654435761) % 997) / 996) for marker_id in marker_ids}
        self.slider = self.button = None
        if not static:
            from matplotlib.widgets import Button, Slider
            slider_ax = self.figure.add_axes((0.14, 0.125, 0.56, 0.025))
            self.slider = Slider(slider_ax, "时间 / s", 0, max(recording.duration, 0.001), valinit=self.position, color="#2b6bc6")
            self.slider.on_changed(self.seek)
            button_ax = self.figure.add_axes((0.79, 0.105, 0.12, 0.045))
            self.button = Button(button_ax, "暂停", color="#e7edf8", hovercolor="#d7e5fb")
            self.button.on_clicked(self.toggle)
        self.timer = self.figure.canvas.new_timer(interval=max(1, round(1000 / refresh_hz)))
        self.timer.add_callback(self.tick)
        self.figure.canvas.mpl_connect("close_event", lambda event: self.timer.stop())
        self.render(self.position)
        self.anchor_clock = time.perf_counter()

    def render(self, position):
        self.position = min(max(position, 0), self.recording.duration)
        current_frame, markers = frame_markers(self.recording, self.marker_ids, self.position)
        for marker_id, artists in self.artists.items():
            for artist in artists:
                artist.set_visible(False)
        current_ids = sorted(markers, key=self.marker_numbers.__getitem__)
        for marker_id in current_ids:
            number = self.marker_numbers[marker_id]
            xyz = markers[marker_id]
            if marker_id not in self.artists:
                color = self.colors[marker_id]
                head, = self.ax.plot([], [], [], linestyle="none", marker="o", markersize=4.5, color=color,
                                     markeredgecolor="white", markeredgewidth=0.5)
                label = self.label_layer.add_label()
                self.artists[marker_id] = (head, label)
            head, label = self.artists[marker_id]
            head.set_data_3d([xyz[0]], [xyz[1]], [xyz[2]])
            head.set_visible(True)
            label.set_position_3d(xyz)
            label.set_text(str(number))
            label.set_visible(True)
        self.details.set_text(
            f"离线回放\n时间  {self.recording.times_s[current_frame]:.3f} / {self.recording.duration:.3f} s\n"
            f"当前帧  {self.recording.frame_numbers[current_frame]}\n当前可见  {len(current_ids)} 个点\n"
            "仅显示当前帧"
        )
        for index, text in enumerate(self.legend_texts):
            if index == len(self.legend_texts) - 1 and len(current_ids) > len(self.legend_texts):
                text.set_text("更多 ID 请导出 CSV 查看")
                text.set_color("#334b6d")
            elif index < len(current_ids):
                marker_id = current_ids[index]
                text.set_text(f"{self.marker_numbers[marker_id]:>2}  →  {marker_id}")
                text.set_color(tuple(float(c) * 0.68 for c in self.colors[marker_id][:3]))
            else:
                text.set_text("")
        self.status.set_text(f"固定编号 · 当前可见 {len(current_ids)} 个点 / 本文件共 {len(self.marker_numbers)} 个原始 ID")
        self.figure.canvas.draw_idle()

    def seek(self, value):
        self.paused = True
        self.anchor_position = float(value)
        if self.button:
            self.button.label.set_text("播放")
        self.render(float(value))

    def toggle(self, event=None):
        if self.paused and self.position >= self.recording.duration:
            self.position = 0
        self.paused = not self.paused
        self.anchor_position = self.position
        self.anchor_clock = time.perf_counter()
        self.button.label.set_text("播放" if self.paused else "暂停")
        self.figure.canvas.draw_idle()

    def tick(self):
        if self.paused:
            return True
        target = self.anchor_position + (time.perf_counter() - self.anchor_clock) * self.speed
        self.render(target)
        if self.slider is not None:
            self.slider.eventson = False
            self.slider.set_val(self.position)
            self.slider.eventson = True
        if target >= self.recording.duration:
            self.paused = True
            if self.button:
                self.button.label.set_text("播放")
        return True

def positive_float(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("必须是大于 0 的有限数值")
    return number

def main():
    # 在这里设置要绘制的 .fmdata 文件；Windows 路径保留前面的 r。
    fmdata_path = DEFAULT_FILE

    parser = argparse.ArgumentParser(description="直接读取已验证版本的 fmdata，回放当前帧小球并标注 1、2、3…")
    parser.add_argument("file", type=Path, nargs="?", default=Path(fmdata_path), help="可选：覆盖 main() 中设置的 fmdata_path")
    parser.add_argument("--processed", type=Path, help="回放滤波结果 processed.npz；指定后不读取默认 fmdata")
    parser.add_argument("--start", type=float, default=0, help="从录制的第几秒开始，默认 0")
    parser.add_argument("--speed", type=positive_float, default=1, help="播放倍速，默认 1")
    parser.add_argument("--refresh-hz", type=positive_float, default=60, help="目标绘图刷新频率，默认 60；不改变原始采样率")
    parser.add_argument("--renderer", choices=("browser", "matplotlib"), default="browser", help="默认浏览器直接绘制；matplotlib 为原回放方式")
    parser.add_argument("--port", type=int, default=0, help="浏览器回放端口，默认自动选择空闲端口")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器，在终端输出回放地址")
    parser.add_argument("--markers", type=int, nargs="+", help="仅显示指定的原始小球 ID，默认全部")
    parser.add_argument("--inspect", action="store_true", help="输出文件信息，不打开回放")
    parser.add_argument("--export-csv", type=Path, help="导出全部原始散点坐标（不覆盖已有文件）")
    parser.add_argument("--snapshot", type=Path, help="保存 --start 时刻的小球编号 PNG，不打开浏览器")
    args = parser.parse_args()
    if not math.isfinite(args.start) or args.start < 0:
        parser.error("--start 必须是大于等于 0 的有限秒数")
    if not 0 <= args.port <= 65535:
        parser.error("--port 必须在 0–65535 之间")
    try:
        if args.processed:
            from modules.mocap.processing import load_processed
            recording = load_processed(args.processed)
        else:
            recording = load_fmdata(args.file)
        if args.start > recording.duration:
            parser.error(f"--start 超出录制时长 {recording.duration:.3f} 秒")
        marker_ids = sorted(set(args.markers) if args.markers else recording.tracks)
        missing = set(marker_ids) - recording.tracks.keys()
        if missing:
            parser.error(f"文件中没有这些小球 ID：{sorted(missing)}")
        summary = recording.summary()
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if args.export_csv:
            export_csv(recording, args.export_csv)
            print(f"坐标已导出：{args.export_csv}")
        if args.inspect and not args.snapshot:
            return 0
        if not args.snapshot and args.renderer == "browser":
            return show_browser(recording, marker_ids, args)
        import matplotlib
        matplotlib.use("Agg" if args.snapshot else "WebAgg")
        if not args.snapshot:
            matplotlib.rcParams["webagg.address"] = "127.0.0.1"
        import matplotlib.pyplot as plt
        plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
        plt.rcParams["axes.unicode_minus"] = False
        player = MarkerPlayer(plt, recording, marker_ids, args.start,
                                  args.speed, args.refresh_hz, static=bool(args.snapshot))
        if args.snapshot:
            args.snapshot.parent.mkdir(parents=True, exist_ok=True)
            player.figure.savefig(args.snapshot, dpi=160, facecolor=player.figure.get_facecolor())
            print(f"真实录制数据的小球编号图已保存：{args.snapshot}")
            plt.close(player.figure)
            return 0
        print("图表在本机浏览器打开：可拖动三维视角、暂停播放或拖动时间滑块。")
        print("编号固定绑定原始 ID；缺失时隐藏并保留编号，新 ID 分配新编号。终端 Ctrl+C 退出。")
        player.timer.start()
        try:
            plt.show()
        except KeyboardInterrupt:
            pass
        finally:
            player.timer.stop()
            plt.close(player.figure)
        return 0
    except (OSError, ValueError, KeyError, struct.error) as exc:
        print(f"读取失败：{exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
