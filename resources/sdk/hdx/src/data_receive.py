import asyncio
import queue
import re
import struct
import sys
import threading
import time
from bleak import BleakClient, BleakScanner


class StableBLEReceiver:
    FRAME_HEADER = 0xA5
    FRAME_CMD = 0x03
    FRAME_LEN = 95
    ADC_DATA_LEN = 90

    # MAC 地址正则：XX:XX:XX:XX:XX:XX
    _MAC_PATTERN = re.compile(r"^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$")

    def __init__(self, uuid, address=None, device_name=None, connect_timeout=15):
        if not address and not device_name:
            print("[错误] 必须提供 address（蓝牙MAC地址）或 device_name（蓝牙名称）至少一项")
            sys.exit(1)

        self.address = address
        self.uuid = uuid.lower() if isinstance(uuid, str) else ""
        self.device_name = device_name or "glove"
        self.connect_timeout = connect_timeout

        self.client = None
        self.running = False
        self.connected = False
        self.data_queue = queue.Queue(maxsize=200)
        self.frame = None
        self.frame_lock = threading.Lock()
        self.loop = None
        self.loop_thread = None
        self.parser_thread = None

        self._stream_buffer = bytearray()
        self._parsed_frames = 0
        self._last_notify_ts = 0
        self._last_heartbeat_ts = 0

    def notification_handler(self, sender, data: bytearray):
        self._last_notify_ts = time.time()
        try:
            self.data_queue.put_nowait(bytes(data))
        except queue.Full:
            pass

    def _calculate_checksum(self, buf):
        return sum(buf) & 0xFF

    def _decode_adc_data(self, payload):
        values = []
        for i in range(0, len(payload), 2):
            values.append(str((payload[i] << 8) | payload[i + 1]))
        return values

    def _parse_frame(self):
        if len(self._stream_buffer) < self.FRAME_LEN:
            return None

        if self._stream_buffer[0] != self.FRAME_HEADER:
            idx = self._stream_buffer.find(bytes([self.FRAME_HEADER, 0x00, 0x5F, self.FRAME_CMD]))
            if idx > 0:
                del self._stream_buffer[:idx]
            else:
                del self._stream_buffer[:-3]
                return None

        if len(self._stream_buffer) < self.FRAME_LEN:
            return None

        frame = self._stream_buffer[:self.FRAME_LEN]

        len_h = frame[1]
        len_l = frame[2]
        if (len_h << 8) | len_l != self.FRAME_LEN:
            del self._stream_buffer[0]
            return None

        if frame[3] != self.FRAME_CMD:
            del self._stream_buffer[0]
            return None

        recv_checksum = frame[-1]
        calc_checksum = self._calculate_checksum(frame[:-1])
        if recv_checksum != calc_checksum:
            del self._stream_buffer[0]
            return None

        payload = frame[4:-1]
        del self._stream_buffer[:self.FRAME_LEN]

        self._parsed_frames += 1
        return self._decode_adc_data(payload)

    def parser_thread_func(self):
        while self.running:
            try:
                data = self.data_queue.get(timeout=0.1)
                self._stream_buffer.extend(data)
                if len(self._stream_buffer) > 512:
                    del self._stream_buffer[:-256]

                while True:
                    frame = self._parse_frame()
                    if frame is None:
                        break
                    with self.frame_lock:
                        self.frame = frame
            except queue.Empty:
                continue

    async def _scan_device(self):
        """根据配置扫描蓝牙设备：优先按地址，其次按名称。"""
        # 1. 如果有地址，优先按地址扫描
        if self.address:
            tag = f"MAC {self.address}"
            print(f"[信息] 按地址扫描设备 {tag}...")
            device = await BleakScanner(
                detection_mode=2
            ).find_device_by_address(
                self.address, timeout=10.0,
            )
            if device:
                return device
            print(f"[警告] 未找到地址 {self.address} 的设备")

        # 2. 地址没找到或没有地址，按名称扫描
        if self.device_name and self.device_name != "glove":
            print(f"[信息] 按名称扫描设备 '{self.device_name}'...")
            device = await BleakScanner.find_device_by_filter(
                lambda d, ad: d.name is not None and d.name == self.device_name,
                timeout=10.0,
            )
            if device:
                return device
            print(f"[警告] 未找到名称 '{self.device_name}' 的设备")

        return None

    async def _connect_and_run(self, success_event):
        """扫描、连接、订阅、维持连接；断开后自动重连，直到 running=False。"""
        reconnect_interval = 3.0
        first_connect = True

        while self.running:
            try:
                tag = "首次连接" if first_connect else f"重连 (间隔 {reconnect_interval:.1f}s)"
                print(f"[信息] {tag} | 开始扫描...")

                device = await self._scan_device()
                if not device:
                    desc = self.address or self.device_name
                    print(f"[错误] 未找到设备 ({desc})")
                    await asyncio.sleep(reconnect_interval)
                    continue

                print(f"[信息] 找到设备: {device.name} ({device.address})")
                print("[信息] 正在连接...")

                client = BleakClient(device, timeout=self.connect_timeout)
                await client.connect()
                
                try:
                    await client.write_gatt_char(
                        "0000fff2-0000-1000-8000-00805f9b34fb",
                        b"\x01",
                        response=False
                    )
                    print(f"[信息] 已发送连接保持指令")
                except Exception as e:
                    print(f"[警告] 连接保持指令失败: {e}")

                self.client = client
                self.connected = True
                reconnect_interval = 3.0          # 成功后重置重连间隔
                print("[信息] 蓝牙已连接")

                await client.start_notify(self.uuid, self.notification_handler)
                print(f"[信息] 已订阅特征: {self.uuid}")

                # 首次成功才通知外部
                if first_connect:
                    first_connect = False
                    success_event.set()

                # ── 维持连接：检测断开并退出 ──
                try:
                    while self.running and client.is_connected:
                        if time.time() - self._last_notify_ts > 5.0:
                            print(f"[警告] {self.device_name} 长时间无数据")
                        await asyncio.sleep(0.5)
                finally:
                    self.connected = False
                    try:
                        await client.stop_notify(self.uuid)
                    except Exception:
                        pass

                # 走到这里说明连接断了（或 running=False）
                if self.running:
                    print("[警告] 设备断开，准备重新连接...")

            except asyncio.TimeoutError:
                print("[错误] 连接超时")
            except Exception as e:
                print(f"[错误] 连接异常: {e}")
            finally:
                self.connected = False
                if self.client is not None:
                    c = self.client; self.client = None
                    try:
                        if c.is_connected:
                            try: await c.stop_notify(self.uuid)
                            except Exception: pass
                            await c.disconnect()
                    except Exception:
                        pass

            # 等待后重试（指数退避）
            if self.running:
                await asyncio.sleep(reconnect_interval)
                reconnect_interval = min(reconnect_interval * 1.5, 10.0)

    def connect(self):
        if self.running:
            return self.connected

        self.running = True
        self._stream_buffer.clear()

        self.loop = asyncio.new_event_loop()
        success_event = threading.Event()

        def run_loop():
            asyncio.set_event_loop(self.loop)
            try:
                self.loop.run_until_complete(self._connect_and_run(success_event))
            except RuntimeError as e:
                if "Event loop stopped" in str(e):
                    pass
                else:
                    raise

        self.loop_thread = threading.Thread(target=run_loop, daemon=True)
        self.loop_thread.start()

        # 无论首次连接是否成功，都启动解析线程（重连成功后即可工作）
        self.parser_thread = threading.Thread(target=self.parser_thread_func, daemon=True)
        self.parser_thread.start()

        # 等待首次连接成功（内部会自动重连）
        if not success_event.wait(timeout=self.connect_timeout + 10):
            print("[错误] 首次连接超时，后台仍在尝试重连...")
            # 不再 stop()，让 _connect_and_run 继续自动重连
            return False

        print("[信息] 蓝牙接收器已启动")
        print(f"[信息] 协议: [0xA5][0x00][0x5F][0x03][90字节ADC][CHECKSUM]")
        return True

    def get_data(self):
        with self.frame_lock:
            if self.frame:
                frame = self.frame
                self.frame = None
                return frame
            return None

    def stop(self):
        if not self.running:
            return

        self.running = False
        print("[信息] 正在停止蓝牙接收器...")

        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(self.loop.stop)

        if self.parser_thread:
            self.parser_thread.join(timeout=1)

        if self.loop_thread:
            self.loop_thread.join(timeout=2)

        self.data_queue.queue.clear()
        print("[信息] 蓝牙接收器已停止")

    def print_stats(self):
        now = time.time()
        if now - self._last_notify_ts < 2.0:
            print(f"[统计] 已解析帧数: {self._parsed_frames}")
