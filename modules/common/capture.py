# -*- coding: utf-8 -*-
"""Capture BLE tactile arrays and FZMotion markers, rigid bodies and hands.

Python 3.12+, bleak, pyzmq and protobuf; --demo uses the standard library only.
Protocol: supplied LuMoSDK V200R001C00B014, ZeroMQ SUB + Protobuf at TCP 6868.
No ROS or vendor native binaries are required.
"""

import argparse
import asyncio
from collections import deque
import csv
from dataclasses import asdict
from datetime import datetime, timezone
import json
import logging
import math
from pathlib import Path
import struct
import sys
import time


LOG = logging.getLogger("capture")
NOTIFY_UUID = "0000fff1-0000-1000-8000-00805f9b34fb"
KEEPALIVE_UUID = "0000fff2-0000-1000-8000-00805f9b34fb"


from modules.common.samples import Sample, make_sample
from modules.common.pairing import Pairer
from modules.common.recorder import Recorder
from modules.glove.protocol import A5Decoder, NOTIFY_UUID, KEEPALIVE_UUID
from modules.glove.receiver import GloveReceiverMixin
from modules.mocap.receiver import MocapReceiverMixin

class Capture(GloveReceiverMixin, MocapReceiverMixin):
    def __init__(self, args, recorder, preview=None):
        self.args = args
        self.recorder = recorder
        self.preview = preview
        self.queue = asyncio.Queue(maxsize=10000)
        self.stop = asyncio.Event()
        self.producers_done = asyncio.Event()
        self.glove_only = getattr(args, "glove_only", False)
        self.combined = not args.mocap_only and not self.glove_only
        self.states = {"glove": "未启用" if args.mocap_only else "等待连接",
                       "mocap": "未启用" if self.glove_only else "等待连接"}
        self.fatal = None
        self.protocol_errors = 0
        self.mocap_frame_gaps = 0
        self.mocap_duplicate_frames = 0
        self.mocap_stream_resets = 0

    def emit(self, sample):
        try:
            self.queue.put_nowait(sample)
            if self.preview is not None and sample.source == "glove":
                self.preview.publish(sample)
        except asyncio.QueueFull:
            self.fatal = "记录队列已满，已停止采集，避免静默丢帧"
            self.stop.set()



    async def demo_source(self, source, frequency):
        self.states[source] = "模拟数据"
        sequence = 0
        start = time.perf_counter()
        while not self.stop.is_set():
            sequence += 1
            t = time.perf_counter() - start
            if source == "glove":
                data = {"adc": [round(25 + 700 * (1 + math.sin(t * 3 + i * 0.3))) for i in range(45)]}
            else:
                from modules.mocap.demo import demo_assets
                data = demo_assets(sequence, t, self.recorder.skeleton_space)
            self.emit(make_sample(source, sequence, data))
            await asyncio.sleep(max(0, start + sequence / frequency - time.perf_counter()))

    async def consume(self):
        pairer = Pairer(self.args.max_delta_ms)
        latest = None
        latest_samples = {}
        last_print = last_flush = 0
        # Stop requests also trigger asynchronous BLE teardown; notifications
        # accepted during that teardown must still be drained to disk.
        while not self.producers_done.is_set() or not self.queue.empty():
            try:
                sample = await asyncio.wait_for(self.queue.get(), 0.01)
                self.recorder.raw(sample)
                latest_samples[sample.source] = sample
                if self.combined:
                    pairer.add(sample)
                # Drain already-received samples before finalizing a time window.
                while not self.queue.empty():
                    sample = self.queue.get_nowait()
                    self.recorder.raw(sample)
                    latest_samples[sample.source] = sample
                    if self.combined:
                        pairer.add(sample)
            except asyncio.TimeoutError:
                pass
            for record in pairer.ready(time.perf_counter_ns()):
                self.recorder.pair(record)
                latest = record
            now = time.perf_counter()
            if now - last_flush >= 1:
                self.recorder.flush()
                last_flush = now
            if now - last_print >= 1 / self.args.print_hz:
                LOG.info("手套[%s] 动捕[%s] 累计帧 %d/%d，配对 %d，未匹配 %d",
                         self.states["glove"], self.states["mocap"],
                         self.recorder.counts["glove"], self.recorder.counts["mocap"],
                         self.recorder.counts["paired"], self.recorder.counts["unmatched"])
                fresh = {source: sample.data for source, sample in latest_samples.items()
                         if now - sample.received_monotonic_ns / 1e9 <= self.args.data_timeout}
                if fresh:
                    LOG.info("最新 ADC=%s | 最新散点=%s | 最近配对 dt_ms=%s",
                             fresh.get("glove", {}).get("adc"), fresh.get("mocap", {}).get("markers"),
                             latest["delta_ms"] if latest and "glove" in fresh else None)
                last_print = now
        for record in pairer.ready(time.perf_counter_ns(), flush=True):
            self.recorder.pair(record)
        self.recorder.flush()

async def run(args, recorder, preview=None):
    capture = Capture(args, recorder, preview)
    producers = []
    consumer = None

    async def guarded(coroutine):
        try:
            await coroutine
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            capture.fatal = str(exc)
            capture.stop.set()

    async def watch_window():
        while not preview.stop.is_set() and not capture.stop.is_set():
            await asyncio.sleep(0.05)
        capture.stop.set()

    try:
        sources = []
        if not capture.glove_only:
            sources.append(capture.demo_source("mocap", 100) if args.demo else capture.mocap())
        if not args.mocap_only:
            sources.append(capture.demo_source("glove", 120) if args.demo else capture.glove())
        producers = [asyncio.create_task(guarded(source)) for source in sources]
        if preview is not None:
            producers.append(asyncio.create_task(guarded(watch_window())))
        consumer = asyncio.create_task(guarded(capture.consume()))
        if args.duration:
            try:
                await asyncio.wait_for(capture.stop.wait(), args.duration)
            except asyncio.TimeoutError:
                pass
        else:
            await capture.stop.wait()
    finally:
        capture.stop.set()
        for task in producers:
            task.cancel()
        await asyncio.gather(*producers, return_exceptions=True)
        capture.producers_done.set()
        if consumer is not None:
            await consumer
        if capture.fatal is None:
            if not capture.glove_only and recorder.counts["mocap"] == 0:
                capture.fatal = "未收到动捕帧；检查 FZMotion 开始传输、IP、TCP SDK 端口和防火墙"
            elif not capture.glove_only and recorder.counts["mocap_with_assets"] == 0:
                capture.fatal = "收到动捕帧但没有散点、刚体或骨架资产；请检查传输勾选（灵巧手需自定义骨骼）"
            elif not args.mocap_only and recorder.counts["glove"] == 0:
                capture.fatal = "未收到有效触觉帧；检查手套电源、蓝牙名称/地址及是否被其他程序占用"
            elif capture.combined and recorder.counts["paired_with_assets"] == 0:
                capture.fatal = "两路数据没有形成包含动捕资产的有效配对；检查接收时差和最大匹配窗口"
        recorder.metadata.update({
            "finished_utc": datetime.now(timezone.utc).isoformat(),
            "counts": recorder.counts,
            "protocol_errors": capture.protocol_errors,
            "fatal_error": capture.fatal,
            "capture_ok": capture.fatal is None,
            "mocap_frame_gaps": capture.mocap_frame_gaps,
            "mocap_duplicate_frames": capture.mocap_duplicate_frames,
            "mocap_stream_resets": capture.mocap_stream_resets,
        })
        recorder.write_metadata()
        recorder.close()
        LOG.info("采集结束：%s；数据目录：%s", recorder.counts, recorder.directory)
    if capture.fatal:
        raise RuntimeError(capture.fatal)

def positive_float(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("必须是大于 0 的有限数值")
    return number

def main(argv=None):
    parser = argparse.ArgumentParser(description="采集手套触觉及 FZMotion 散点、刚体和灵巧手（无需 ROS）")
    parser.add_argument("--name", default="TG629-L", help="手套蓝牙名，注意短横线与下划线")
    parser.add_argument("--address", help="可选：手套蓝牙地址，优先于名称")
    parser.add_argument("--uuid", default=NOTIFY_UUID)
    parser.add_argument("--mocap-host", default="127.0.0.1", help="运行 FZMotion 的电脑 IP/主机名；两台电脑时填写远端地址")
    parser.add_argument("--sdk-port", type=int, default=6868, help="SDK ZeroMQ TCP 端口，默认 6868；不使用 VRPN 3883")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--mocap-only", action="store_true", help="仅保存动捕散点、刚体及骨架/灵巧手，不连接蓝牙")
    modes.add_argument("--glove-only", action="store_true", help="仅接收并保存手套 ADC，不连接动捕")
    parser.add_argument("--connect-timeout", type=positive_float, default=10.0, help="每次订阅等待首个有效 SDK 帧的秒数")
    parser.add_argument("--data-timeout", type=positive_float, default=5.0, help="SDK 无新数据超过此秒数后重新订阅，默认 5 秒")
    parser.add_argument("--max-delta-ms", type=positive_float, default=30.0, help="两路接收时间最大匹配差，默认 30 ms")
    parser.add_argument("--coordinate-unit", choices=("unknown", "m", "mm", "cm"), default="unknown", help="仅记录已确认的单位，不换算；默认 unknown")
    parser.add_argument("--up-axis", choices=("unknown", "Y", "Z"), default="unknown", help="仅记录 FZMotion 的轴向设置，不转换")
    parser.add_argument("--skeleton-space", choices=("unknown", "world", "local"), default="unknown",
                        help="匹配 FZMotion 骨骼传输设置：world=绝对，local=相对；未确认时 unknown，不猜测")
    parser.add_argument("--output", type=Path, default=Path("datasets/combined"), help="输出根目录，每次运行新建会话文件夹")
    parser.add_argument("--print-hz", type=positive_float, default=2.0, help="终端显示频率，不限制接收频率")
    parser.add_argument("--duration", type=positive_float, help="运行秒数，默认直到 Ctrl+C")
    parser.add_argument("--demo", action="store_true", help="明确标记的模拟数据，不连接蓝牙或 FZMotion")
    parser.add_argument("--live-tactile", action="store_true", help="录制同时打开实时触觉热力图和曲线")
    parser.add_argument("--vmax", type=positive_float, default=500, help="实时触觉色标上限，默认 500")
    parser.add_argument("--history-seconds", type=positive_float, default=30, help="实时触觉曲线显示最近秒数，默认 30")
    parser.add_argument("--fps", type=positive_float, default=20, help="实时触觉界面刷新率，不限制录制帧率")
    args = parser.parse_args(argv)
    if args.live_tactile and args.mocap_only:
        parser.error("--live-tactile 需要手套或联合采集模式")
    if not 1 <= args.sdk_port <= 65535:
        parser.error("--sdk-port 必须在 1–65535 之间")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    session = datetime.now().strftime("%Y%m%d_%H%M%S") + f"_{time.time_ns() % 1_000_000_000:09d}"
    recorder = Recorder(args.output / session, args)
    LOG.info("输出目录：%s", recorder.directory.resolve())
    LOG.info("模式：%s；采集源：%s；Ctrl+C 停止", "模拟数据" if args.demo else "真实设备",
             "手套" if args.glove_only else "动捕" if args.mocap_only else "手套与动捕")
    if not args.mocap_only and not args.glove_only:
        LOG.info("联合记录按本机接收时间匹配，非硬件同步")
    if not args.demo and not args.glove_only:
        LOG.info("动捕接口：LuMoSDK ZeroMQ/Protobuf；保存散点、刚体、骨架/灵巧手及完整 SDK 包；骨架模式=%s", args.skeleton_space)
    try:
        if args.live_tactile:
            from modules.visualization.capture_tactile import run_with_tactile_preview
            run_with_tactile_preview(args, recorder)
        else:
            asyncio.run(run(args, recorder))
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        if "finished_utc" not in recorder.metadata:
            recorder.metadata.update(capture_ok=False, fatal_error=str(exc))
            recorder.write_metadata()
        LOG.error("采集失败：%s", exc)
        return 1
    finally:
        recorder.close()
    return 1 if recorder.metadata.get("fatal_error") else 0

if __name__ == "__main__":
    raise SystemExit(main())
