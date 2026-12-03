"""Shared-clock Gaia replay and local process coordination; SDK imports are deferred."""
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import socket
import subprocess
import sys
import threading
import time

import numpy as np

from notebooks.replay_gaia_ako import DEFAULT_TRAJECTORY, SDK_JOINT_NAMES, load_trajectory, trajectory_summary


class SyncCancelled(RuntimeError):
    pass


def resolve_hardware_python(override=None, *, demo=False):
    """Check module discovery only; never import the SDK or touch serial ports."""
    from modules.common.paths import ROOT, runtime_python
    interpreter = Path(override or runtime_python('capture' if demo else 'hand')).expanduser().absolute()
    if not interpreter.is_file():
        raise FileNotFoundError(f'硬件解释器不存在：{interpreter}')
    probe = ('import importlib.util,json; spec=importlib.util.find_spec("hand"); '
             'print(json.dumps(dict(sdk_available=spec is not None, '
             'sdk_origin=spec.origin if spec else None)))')
    try:
        result = subprocess.run([str(interpreter), '-c', probe], cwd=ROOT,
                                capture_output=True, text=True, timeout=10.)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f'硬件解释器检查超时：{interpreter}') from exc
    if result.returncode:
        raise RuntimeError(f'硬件解释器检查失败：{interpreter}；{result.stderr.strip()}')
    try:
        info = json.loads(result.stdout)
    except ValueError as exc:
        raise RuntimeError(f'硬件解释器检查输出无效：{interpreter}') from exc
    if not demo and not info['sdk_available']:
        raise RuntimeError(f'硬件解释器 {interpreter} 找不到 hand（HandSDK）；'
                           '请用 --hardware-python 指定已安装 HandSDK 的 GaiaHand 环境')
    return interpreter, info


def load_sync_trajectory(path=DEFAULT_TRAJECTORY, *, require_animation=True):
    result = load_trajectory(path)
    result['trajectory_sha256'] = hashlib.sha256((result['directory'] / 'trajectory.npz').read_bytes()).hexdigest()
    result['manifest_sha256'] = hashlib.sha256((result['directory'] / 'manifest.json').read_bytes()).hexdigest()
    result['hashes'] = {k: result[k] for k in ('trajectory_sha256', 'manifest_sha256')}
    directory = result['directory']
    if not require_animation:
        return result
    manifest = json.loads((directory / 'manifest.json').read_text())
    names = manifest['joint_names']
    with np.load(directory / 'trajectory.npz', allow_pickle=False) as z:
        angles = np.array(z['angles'])
        targets = np.array(z['targets'])
    count = len(result['times'])
    if angles.shape != (count, 20) or len(names) != 20 or targets.shape != (count, 21, 3):
        raise ValueError('动画 angles/targets 与硬件轨迹形状不一致')
    valid = result['valid']
    if not np.isfinite(angles[valid]).all() or not np.isfinite(targets[valid]).all():
        raise ValueError('动画有效帧包含非有限值')
    limits = np.array(manifest['joint_limits_rad'])
    if np.any(angles[valid] < limits[:, 0] - 1e-7) or np.any(angles[valid] > limits[:, 1] + 1e-7):
        raise ValueError('动画关节角超出限位')
    active = [names.index(name) for name in SDK_JOINT_NAMES]
    if not np.allclose(angles[valid][:, active], result['positions'][valid], atol=1e-9, rtol=0):
        raise ValueError('动画 angles 与发送的主动关节 controls 不一致')
    for finger in ('index', 'middle', 'ring', 'little'):
        if not np.allclose(angles[valid, names.index(f'right_{finger}_joint_3')],
                           angles[valid, names.index(f'right_{finger}_joint_4')], atol=1e-9, rtol=0):
            raise ValueError('动画被动关节耦合不一致')
    return result


def check_cancel(channel):
    while True:
        message = channel.poll()
        if message is None:
            return
        if message['type'] == 'cancel':
            raise SyncCancelled('同步回放已取消：' + str(message.get('reason', '未提供原因')))
        if message['type'] == 'disconnected':
            raise SyncCancelled('控制进程连接断开，停止同步回放')
        raise RuntimeError(f'意外的同步消息：{message["type"]}')


def wait_until(deadline, channel, *, clock=time.monotonic, sleep=time.sleep, defer_cancel=False):
    cancelled = None
    while True:
        try:
            check_cancel(channel)
        except (SyncCancelled, KeyboardInterrupt) as exc:
            if not defer_cancel:
                raise
            cancelled = exc
        remaining = deadline - clock()
        if remaining <= 0:
            if cancelled:
                raise cancelled
            return
        try:
            sleep(min(.02, remaining))
        except KeyboardInterrupt as exc:
            if not defer_cancel:
                raise
            cancelled = exc


def wait_for_start(channel, *, clock=time.monotonic):
    deadline = clock() + 15.
    while clock() < deadline:
        message = channel.receive(timeout=.1)
        if message is None:
            continue
        if message['type'] == 'cancel':
            raise SyncCancelled('等待同步起点时取消：' + str(message.get('reason', '未提供原因')))
        if message['type'] == 'disconnected':
            raise SyncCancelled('等待同步起点时控制进程连接断开')
        if message['type'] != 'start':
            raise ValueError('缺少共同 start 起点')
        started = float(message['started'])
        if not math.isfinite(started) or not clock() < started <= clock() + 10.:
            raise ValueError('共同 start 起点已过期或无效')
        return started
    raise RuntimeError('等待动画同步起点超时')


def capture_hardware_diagnostics(hand, stage, channel):
    """Read raw SDK feedback between motion stages, never in the playback loop.

    Preserve missing responses and SDK errors; a zero/default array alone is
    not evidence that a device answered, homed, or enabled.
    """
    def serializable(value):
        if isinstance(value, dict):
            return {str(k): serializable(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, np.ndarray)):
            return [serializable(v) for v in value]
        if isinstance(value, np.generic):
            return serializable(value.item())
        if isinstance(value, float) and not math.isfinite(value):
            return None
        if value is None or isinstance(value, (str, bool, int, float)):
            return value
        return repr(value)

    snapshot = dict(type='diagnostic', stage=stage, motor_status={},
                    joint_positions_rad=None, errors=[])
    for motor_id in range(1, 17):
        try:
            snapshot['motor_status'][str(motor_id)] = serializable(
                hand.get_motor_status(motor_id=motor_id, sync=True, timeout=.15))
            if not snapshot['motor_status'][str(motor_id)]:
                snapshot['errors'].append(f'motor {motor_id}: empty status; no confirmed response')
        except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
            snapshot['errors'].append(f'motor {motor_id}: {exc}')
    try:
        snapshot['joint_positions_rad'] = serializable(hand.get_joint_positions(sync=True, timeout=.3))
    except (AttributeError, OSError, RuntimeError, TypeError, ValueError) as exc:
        snapshot['errors'].append(f'joint_positions: {exc}')
    print('Gaia 诊断：' + json.dumps(snapshot, ensure_ascii=False, allow_nan=False), flush=True)
    try:
        channel.send(snapshot)
    except OSError:
        pass  # Loss of the GUI must not block the worker's finally cleanup.
    return snapshot


def verify_motor_readiness(hand, channel):
    """开播前读取真实状态，拒绝把使能命令已入队当成电机已就绪。

    handtest.zip 附带的设备指南记录 fsm_state=7 为已使能状态。
    这不能代替控制模式或回零完成应答；其他状态不擅自切换模式或开播。
    """
    statuses, problems = {}, []
    for motor_id in range(1, 17):
        check_cancel(channel)
        try:
            status = hand.get_motor_status(motor_id=motor_id, sync=True, timeout=.3)
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            status = {'read_error': str(exc)}
        statuses[str(motor_id)] = status
        if (not isinstance(status, dict) or not status.get('online')
                or status.get('fsm_state') != 7 or status.get('error_code') != 0):
            problems.append(f'{motor_id}: {status}')
    report = dict(type='motor_readiness', ready=not problems, motor_status=statuses)
    channel.send(report)
    print('Gaia 电机就绪检查：' + json.dumps(report, ensure_ascii=False), flush=True)
    if problems:
        raise RuntimeError('回放前电机未就绪，不启动轨迹：' + '; '.join(problems))
    return statuses


def monitor_sdk_transport(hand, channel, *, clock=time.monotonic):
    """连接前挂接 SDK 执行/发送记录；阻止准备阶段意外下发位置目标。

    HandSDK 1.1.1 的 move/enable 返回值只确认入队。队列变空也可能只是
    命令已出队，必须同时等待 _execute_command 返回与 _send_raw 成功。
    这里记录的是主机发送完成，不冒充固件应答或电机到位确认。
    """
    driver = hand._hand_instance
    queue_status = driver.get_queue_status
    if queue_status().get('command_queue_size') != 0:
        raise RuntimeError('新建 SDK 实例已有待发命令，拒绝连接或执行回零')
    execute, send = driver._execute_command, driver._send_raw
    trace = dict(driver=driver, queue_status=queue_status, phase='initializing',
                 lock=threading.Lock(), active=0, errors=[], writes=0,
                 position_writes=0, position_times=[])

    def execute_command(command):
        with trace['lock']:
            trace['active'] += 1
        try:
            return execute(command)
        except Exception as exc:
            with trace['lock']:
                trace['errors'].append(str(exc))
            raise
        finally:
            with trace['lock']:
                trace['active'] -= 1

    def send_raw(frame):
        frame = bytes(frame)
        position = (frame[:2] in (b'\x55\xab', b'\x55\xac') or
                    (len(frame) == 20 and frame[:2] == b'\x55\xaa'
                     and 1 <= int.from_bytes(frame[4:8], 'little') <= 16 and frame[14] == 3))
        phase = trace['phase']
        began = clock()
        try:
            if position and phase not in ('playing', 'cleanup'):
                raise RuntimeError(f'{phase} 阶段禁止发送位置目标：{frame.hex(" ")}')
            result = send(frame)
            if result is False:
                raise RuntimeError('SDK 底层发送返回失败')
        except Exception as exc:
            with trace['lock']:
                trace['errors'].append(str(exc))
            raise
        completed = clock()
        with trace['lock']:
            trace['writes'] += 1
            if position:
                trace['position_writes'] += 1
                trace['position_times'].append((began, completed))
        try:
            channel.send(dict(type='hardware_tx', phase=phase, frame_hex=frame.hex(' '),
                              position=position, sent_at=began, completed_at=completed,
                              device_confirmed=False))
        except OSError:
            pass  # GUI 断开由控制循环处理，不让日志阻断 SDK 的 finally 清理。
        return result

    driver._execute_command = execute_command
    driver._send_raw = send_raw
    return trace


def wait_for_sdk_commands(trace, channel, *, position_writes=0, minimum_writes=0, timeout=2.,
                          allow_cancel=True, error_cursor=0, clock=time.monotonic, sleep=time.sleep):
    """等待待发队列和正在执行的命令均结束；超时/后台发送异常立即显式失败。"""
    deadline = clock() + timeout
    while True:
        if allow_cancel:
            check_cancel(channel)
        with trace['lock']:
            errors = trace['errors'][error_cursor:]
            active, written, total = trace['active'], trace['position_writes'], trace['writes']
        if errors:
            raise RuntimeError('SDK 后台发送失败：' + '; '.join(errors))
        queues = trace['queue_status']()
        if (queues.get('command_queue_size') == 0 and active == 0
                and written >= position_writes and total >= minimum_writes):
            return queues
        if clock() >= deadline:
            raise RuntimeError(f'等待 SDK 发送完成超时：队列 {queues}，执行中 {active}，'
                               f'位置帧 {written}/{position_writes}，发送帧 {total}/{minimum_writes}')
        sleep(.002)


def initialize_hardware_link(trace, channel, *, clock=time.monotonic, sleep=time.sleep):
    """只在链路空闲时清除本次连接的接收/应答数据，不声称清除了固件目标。"""
    wait_for_sdk_commands(trace, channel, clock=clock, sleep=sleep)
    trace['driver'].clear_receive_buffer()
    trace['driver'].clear_response_queue()
    channel.send(dict(type='link_initialized', queue_status=trace['queue_status'](),
                      controller_targets_cleared=False))


def enable_motors_sequentially(hand, transport, channel, *, clock=time.monotonic, sleep=time.sleep):
    """沿用 handtest.zip 内 test.ipynb 的逐轴使能方式和 80 ms 间隔。"""
    for motor_id in range(1, 17):
        check_cancel(channel)
        expected_writes = transport['writes'] + 1
        if not hand.enable_motor(motor_id, True):
            raise RuntimeError(f'{motor_id} 号电机使能命令提交失败')
        try:
            wait_for_sdk_commands(transport, channel, minimum_writes=expected_writes,
                                  clock=clock, sleep=sleep)
        except SyncCancelled:
            raise
        except RuntimeError as exc:
            raise RuntimeError(f'{motor_id} 号电机使能发送失败：{exc}') from exc
        if motor_id < 16:
            wait_until(clock() + .08, channel, clock=clock, sleep=sleep)


def replay_synchronized(hand, trajectory, started, channel, *, transport=None,
                        clock=time.monotonic, sleep=time.sleep):
    """Publish only successfully sent poses; rendering can never delay this loop."""
    if not math.isfinite(started) or started <= clock():
        raise ValueError('共同 start 起点必须在将来')
    if not hand.is_connected():
        raise RuntimeError('手未连接')
    times, valid = trajectory['times'], trajectory['valid']
    index = sent = skipped = 0
    lateness = 0.
    if transport is not None:
        transport['phase'] = 'waiting_start'
    channel.send(dict(type='armed', started=started))
    while index < len(times):
        wait_until(started + float(times[index]), channel, clock=clock, sleep=sleep)
        latest = max(index, min(len(times) - 1,
                     int(np.searchsorted(times, clock() - started + 1e-12, side='right')) - 1))
        candidates = np.flatnonzero(valid[index:latest + 1]) + index
        if len(candidates):
            selected = int(candidates[-1])
            skipped += len(candidates) - 1
            check_cancel(channel)
            sent_at = clock()
            queued_at = sent_at
            previous_writes = transport['position_writes'] if transport is not None else 0
            if transport is not None:
                transport['phase'] = 'playing'  # 共同起点已到，才允许位置帧进入发送层。
            success = hand.move_joints_pos(trajectory['positions'][selected].tolist(), speed=1, use_broadcast=True)
            if not success:
                raise RuntimeError(f'位置指令发送失败，停止同步：索引 {selected}，源帧 {trajectory["frame_numbers"][selected]}')
            if transport is not None:
                # 16 关节广播实际由 AB/AC 两个底层帧组成，两个都发送后才发布进度。
                wait_for_sdk_commands(transport, channel, position_writes=previous_writes + 2,
                                      clock=clock, sleep=sleep)
                sent_at = transport['position_times'][previous_writes][0]
            lateness = max(lateness, sent_at - started - float(times[selected]))
            channel.send(dict(type='frame', index=selected, source_frame=int(trajectory['frame_numbers'][selected]),
                              sample_time=float(times[selected]), sent_at=sent_at, completed_at=clock(),
                              queued_at=queued_at, transport_confirmed=transport is not None,
                              device_confirmed=False))
            sent += 1
        index = latest + 1
    wait_until(started + trajectory['duration_s'], channel, clock=clock, sleep=sleep)
    report = dict(duration_s=trajectory['duration_s'], elapsed_s=clock() - started,
                  sent_frames=sent, invalid_frames=int((~valid).sum()), skipped_late_frames=skipped,
                  max_lateness_s=max(0., lateness))
    channel.send(dict(type='playback_done', **report))
    return report


class JsonChannel:
    """Dedicated socket, separate from SDK stdout. Reader thread never touches GUI."""
    def __init__(self, connection):
        self.connection = connection
        self.messages = queue.Queue()
        self.lock = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            with self.connection.makefile('r', encoding='utf-8') as stream:
                for line in stream:
                    self.messages.put(json.loads(line))
        except (OSError, ValueError) as exc:
            self.messages.put(dict(type='protocol_error', error=str(exc)))
        finally:
            self.messages.put(dict(type='disconnected'))

    def send(self, message):
        payload = (json.dumps(message, allow_nan=False) + '\n').encode('utf-8')
        with self.lock:
            self.connection.sendall(payload)

    def receive(self, timeout=.1):
        try:
            return self.messages.get(timeout=timeout)
        except queue.Empty:
            return None

    def poll(self):
        return self.receive(timeout=0)

    def close(self):
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.connection.close()


class DemoHand:
    """Explicit offline demonstration, never imports HandSDK or serial detection."""
    def __init__(self):
        from types import SimpleNamespace
        self.hand_type = SimpleNamespace(value='GaiaHand20')
        self.hand_side = SimpleNamespace(value='right')
        self._hand_instance = SimpleNamespace(_send_raw=lambda frame: None)
        self.connected = False

    def connect(self):
        self.connected = True
        return True

    def is_connected(self):
        return self.connected

    def config_pos_lpf_lv(self, **kwargs):
        return True

    def enable_all_motors_broadcast(self, enabled):
        return True

    def move_joints_pos(self, positions, speed, use_broadcast):
        return True

    def close(self):
        self.connected = False


class SyncSession:
    """Own one worker and its logs. A GUI must be drawn before launch()."""
    TERMINAL = ('finished', 'failed', 'cancelled', 'forced_termination')

    def __init__(self, options, log_dir, *, trajectory=None, hardware_runtime=None):
        self.options = dict(options)
        self.trajectory = load_sync_trajectory(options['output']) if trajectory is None else trajectory
        self.options.update(self.trajectory['hashes'])
        if hardware_runtime is None:
            hardware_runtime = resolve_hardware_python(
                self.options.get('hardware_python'), demo=bool(self.options.get('demo')))
        interpreter, self.runtime_info = hardware_runtime
        self.options['hardware_python'] = str(interpreter)
        self.log_dir = Path(log_dir).expanduser().resolve()
        source = self.trajectory['directory']
        manifest = json.loads((source / 'manifest.json').read_text())
        raw = Path(manifest['session']).resolve()
        if self.log_dir.is_relative_to(source) or self.log_dir.is_relative_to(raw):
            raise ValueError('运行日志必须放在原始录制和轨迹目录之外')
        self.log_dir.mkdir(parents=True, exist_ok=False)
        self.state, self.stage = 'prepared', 'prepared'
        self.process = self.channel = self.hardware_log = None
        self.started = self.last_frame = None
        self.last_message = {}
        self.result = None
        self.created = time.monotonic()
        self.cancel_requested = False
        self.cancel_reason = None
        self.closed = False

    def _record(self, message):
        event = dict(message, received_at=time.monotonic())
        with (self.log_dir / 'events.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + '\n')

    def _finish(self, state, message):
        self.state = self.stage = state
        self.last_message = message
        self.result = dict(state=state, demo=bool(self.options.get('demo')), started=self.started,
                           trajectory=str(self.trajectory['directory']),
                           **self.trajectory['hashes'], result=message.get('result'),
                           error=message.get('error'), cancel_reason=self.cancel_reason,
                           cleanup_errors=message.get('cleanup_errors', []))
        temporary = self.log_dir / 'result.json.tmp'
        temporary.write_text(json.dumps(self.result, ensure_ascii=False, indent=2) + '\n')
        temporary.replace(self.log_dir / 'result.json')
        if state in ('failed', 'forced_termination'):
            print(f'Gaia 同步失败：{message.get("error")}；日志：{self.log_dir}', file=sys.stderr, flush=True)

    def launch(self):
        from modules.common.paths import ROOT
        if self.process is not None:
            raise RuntimeError('本次同步会话只能启动一次')
        interpreter = Path(self.options['hardware_python'])
        if not interpreter.is_file():
            raise FileNotFoundError(f'硬件解释器不存在：{interpreter}')
        local, remote = socket.socketpair()
        self.channel = JsonChannel(local)
        self.hardware_log = (self.log_dir / 'hardware.log').open('w', encoding='utf-8')
        try:
            self.process = subprocess.Popen(
                [str(interpreter), '-u', '-m', 'modules.retargeting.gaia_sync_worker',
                 '--fd', str(remote.fileno()), '--options', json.dumps(self.options)],
                cwd=ROOT, pass_fds=(remote.fileno(),), stdin=subprocess.DEVNULL,
                stdout=self.hardware_log, stderr=subprocess.STDOUT, start_new_session=True)
        except BaseException:
            self.channel.close()
            self.hardware_log.close()
            raise
        finally:
            remote.close()
        self.state, self.stage = 'preparing', 'connecting'
        self._record(dict(type='launched', demo=bool(self.options.get('demo')), interpreter=str(interpreter)))

    def poll(self):
        if self.channel is None:
            return
        while True:
            message = self.channel.poll()
            if message is None:
                break
            self._record(message)
            if self.state in self.TERMINAL:
                if message['type'] in ('finished', 'failed', 'cancelled'):
                    # Preserve the coordinator error while retaining the
                    # worker's subsequent finally/cleanup outcome.
                    self.result['worker_state'] = message['type']
                    self.result['worker_error'] = message.get('error')
                    self.result['cancel_reason'] = self.cancel_reason
                    self.result['cleanup_errors'] = list(dict.fromkeys(
                        self.result['cleanup_errors'] + message.get('cleanup_errors', [])))
                    temporary = self.log_dir / 'result.json.tmp'
                    temporary.write_text(json.dumps(self.result, ensure_ascii=False, indent=2) + '\n')
                    temporary.replace(self.log_dir / 'result.json')
                continue
            kind = message['type']
            self.last_message = message
            if kind == 'stage':
                self.stage = message['stage']
                labels = dict(connecting='连接右手', homing='厂家机械回零：实物会动作，动画暂停',
                              homing_skipped='已跳过启动机械回零',
                              enabling='配置 LPF 并逐个使能电机', checking_motors='检查各电机是否已就绪',
                              software_zero='轨迹停止，执行软件回零和清理')
                print('Gaia 阶段：' + labels.get(self.stage, self.stage), flush=True)
            elif kind == 'ready':
                if self.started is not None:
                    self._finish('failed', dict(error='重复的硬件 ready'))
                    self.cancel('duplicate_ready')
                    continue
                if self.cancel_requested:
                    self.cancel('cancel_pending_before_start')
                    continue
                self.started = time.monotonic() + self.options.get('start_delay', .5)
                self.channel.send(dict(type='start', started=self.started))
                self.stage = 'waiting_start'
            elif kind == 'armed':
                if self.started is None or message['started'] != self.started:
                    self._finish('failed', dict(error='硬件起点与动画不一致'))
                    self.cancel('start_mismatch')
                else:
                    self.state = 'armed'
            elif kind == 'frame':
                index = message['index']
                if (self.started is None or message['sent_at'] < self.started
                        or (not self.options.get('demo') and message.get('transport_confirmed') is not True)
                        or not 0 <= index < len(self.trajectory['times'])
                        or not self.trajectory['valid'][index]
                        or (self.last_frame is not None and index <= self.last_frame)):
                    self._finish('failed', dict(error='收到无效或提前的硬件帧'))
                    self.cancel('invalid_frame')
                else:
                    if self.state != 'playing':
                        print('Gaia 阶段：开始发送轨迹，动画跟随发送帧', flush=True)
                    self.last_frame = index
                    self.state = self.stage = 'playing'
            elif kind == 'playback_done':
                self.state, self.stage = 'cleaning_up', 'software_zero'
            elif kind in ('finished', 'failed', 'cancelled'):
                self._finish(kind, message)
            elif kind in ('protocol_error', 'disconnected'):
                self._finish('failed', dict(error=message.get('error', '硬件进程连接意外断开，清理未确认')))
                self.cancel('worker_disconnected')
        timeout = (self.started + self.trajectory['duration_s'] + 20. if self.started else
                   self.created + self.options['home_wait'] + 45.)
        if self.process is not None and self.state not in self.TERMINAL and time.monotonic() > timeout:
            self._finish('failed', dict(error='硬件进程超时，正在请求停止与回零'))
            self.cancel('worker_timeout')

    def cancel(self, reason='explicit_cancel'):
        if not self.cancel_requested:
            self.cancel_reason = reason
            try:
                self._record(dict(type='cancel_requested', reason=reason,
                                  state=self.state, stage=self.stage))
            except OSError:
                pass  # 日志写入失败也不能阻止停止指令。
            print('Gaia 请求停止：' + str(reason), file=sys.stderr, flush=True)
        self.cancel_requested = True
        if self.channel:
            try:
                self.channel.send(dict(type='cancel', reason=self.cancel_reason))
            except OSError:
                pass

    def shutdown(self):
        if self.process is None or self.closed:
            return
        if self.state not in self.TERMINAL:
            self.cancel('coordinator_shutdown')
        # Mechanical-home waits must finish before software-zero. Keep the
        # channel alive so the worker's finally can report cleanup completion.
        deadline = time.monotonic() + self.options['home_wait'] + 20.
        try:
            while self.process.poll() is None and time.monotonic() < deadline:
                self.poll()
                time.sleep(.02)
            self.poll()
            if self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=3.)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=3.)
                self._finish('forced_termination', dict(error='硬件进程无响应，已终止；回零/下使能未确认'))
            if self.state not in self.TERMINAL:
                self._finish('failed', dict(error=f'硬件进程退出 {self.process.returncode}，无清理完成消息'))
        finally:
            self.channel.close()
            self.hardware_log.close()
            self.closed = True


def main(argv=None):
    """兼容旧的模块入口；完整主流程位于用户运行的 workflow 文件。"""
    from workflow.retargeting.fzmotion_gaia_sync import main as workflow_main
    return workflow_main(argv)


if __name__ == '__main__':
    raise SystemExit(main())

