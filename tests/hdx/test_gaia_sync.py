"""Offline sync contracts. Never import or connect to a real hand."""
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from tests.hdx.test_gaia_ako_sender import Clock, Hand, bundle

ROOT = Path(__file__).resolve().parents[2]


class LifecycleHand(Hand):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._hand_instance = QueuedDriver()
        def send(frame):
            if frame[:8] == bytes.fromhex('55 AA 00 14 FE 00 00 00'):
                self.send_raw(frame)
        self._hand_instance._send_raw = send

    def move_joints_pos(self, *args, **kwargs):
        success = super().move_joints_pos(*args, **kwargs)
        if success:
            self._hand_instance._execute_command([b'\x55\xab' + bytes(18), b'\x55\xac' + bytes(18)])
        return success

    def hand_zero(self):
        result = super().hand_zero()
        self._hand_instance._execute_command([bytes.fromhex('55 AA 00 14') +
            i.to_bytes(4, 'little') + bytes(6) + bytes([3, 0, 0, 0, 0, 0]) for i in range(1, 17)])
        return result

    def get_motor_status(self, motor_id, sync, timeout):
        return {'motor_id': motor_id, 'online': True, 'fsm_state': 7, 'error_code': 0}

    def connect(self):
        self.events.append(('connect', self.clock()))
        return True

    def config_pos_lpf_lv(self, device_id, level):
        assert (device_id, level) == (255, 3)
        self.events.append(('lpf', self.clock()))
        return True

    def enable_all_motors_broadcast(self, enabled):
        self.events.append(('broadcast_enable' if enabled else 'disable', self.clock()))
        self._hand_instance._execute_command([b'\x55\xb1' + bytes(18)])
        return True

    def enable_motor(self, motor_id, enable):
        assert enable is True
        self.events.append(('enable', self.clock(), motor_id))
        self._hand_instance._execute_command([bytes.fromhex('55 AA 00 14') +
            motor_id.to_bytes(4, 'little') + bytes(6) + bytes([1, 0, 0, 0, 0, 0])])
        return True

    def close(self):
        self.events.append(('close', self.clock()))


class Channel:
    def __init__(self, clock, cancel_at=None):
        self.clock, self.cancel_at = clock, cancel_at
        self.messages = []

    def send(self, message):
        self.messages.append(dict(message, observed_at=self.clock()))

    def poll(self):
        if self.cancel_at is not None and self.clock() >= self.cancel_at:
            self.cancel_at = None
            return {'type': 'cancel'}
        return None

    def receive(self, timeout):
        return {'type': 'start', 'started': self.clock() + .25}


def options(path):
    return dict(output=str(path), home_wait=10., start_delay=.5, port=None, demo=False)


def lifecycle(tmp_path, *, fail_at=None, cancel_at=None):
    from modules.retargeting.gaia_sync_worker import load_notebook_definitions
    clock = Clock()
    hand = LifecycleHand(clock, fail_at=fail_at)
    channel = Channel(clock, cancel_at)
    namespace = load_notebook_definitions()
    path = bundle(tmp_path / 'trajectory')
    return namespace, clock, hand, channel, path


@pytest.mark.parametrize('skip_home', [False, True])
def test_notebook_homes_before_shared_start_and_cleans_up(tmp_path, skip_home):
    ns, clock, hand, channel, path = lifecycle(tmp_path)
    opts = dict(options(path), skip_home=True) if skip_home else options(path)
    result = ns['run_hardware_sync'](opts, channel, hand=hand, clock=clock, sleep=clock.sleep)
    events = [e[0] for e in hand.events]
    assert events == (['connect'] + ([] if skip_home else ['mechanical_zero']) + ['lpf'] + ['enable'] * 16
                      + ['position', 'position', 'position', 'software_zero', 'disable', 'close'])
    enables = [e for e in hand.events if e[0] == 'enable']
    assert [e[2] for e in enables] == list(range(1, 17))
    np.testing.assert_allclose(np.diff([e[1] for e in enables]), .08)
    if not skip_home:
        assert hand.events[1][2] == bytes.fromhex('55 AA 00 14 FE 00 00 00 00 00 00 00 00 00 03 00 2D EF 00 00')
    skipped_wait = 10. if skip_home else 0.
    ready = next(m for m in channel.messages if m['type'] == 'ready')
    assert ready['observed_at'] == pytest.approx(64.7 - skipped_wait)
    np.testing.assert_allclose([t for t, _ in hand.calls], np.array([64.95, 65.15, 65.25]) - skipped_wait)
    np.testing.assert_allclose(hand.calls[0][1], np.arange(15, -1, -1) * .01)
    assert result['duration_s'] == pytest.approx(.3)
    assert result['sent_frames'] == 3
    assert clock() == pytest.approx(67.25 - skipped_wait)


def test_failure_stops_following_commands_and_still_cleans_up(tmp_path):
    ns, clock, hand, channel, path = lifecycle(tmp_path, fail_at=1)
    with pytest.raises(RuntimeError, match='发送失败'):
        ns['run_hardware_sync'](options(path), channel, hand=hand, clock=clock, sleep=clock.sleep)
    assert len(hand.calls) == 1
    assert [e[0] for e in hand.events][-3:] == ['software_zero', 'disable', 'close']


@pytest.mark.parametrize('bad_status', [
    {'online': True, 'error_code': 0, 'fsm_state': 0},
    {'online': False, 'error_code': 0, 'fsm_state': 7},
    {'online': True, 'error_code': 8, 'fsm_state': 7},
    {},
])
def test_sdk_enable_success_cannot_start_replay_with_disabled_motor(tmp_path, bad_status):
    ns, clock, hand, channel, path = lifecycle(tmp_path)
    hand.get_motor_status = lambda motor_id, **kwargs: dict(
        motor_id=motor_id, **(bad_status if motor_id == 5 else
                              {'online': True, 'error_code': 0, 'fsm_state': 7}))
    with pytest.raises(RuntimeError, match='电机未就绪.*5'):
        ns['run_hardware_sync'](options(path), channel, hand=hand, clock=clock, sleep=clock.sleep)
    assert not hand.calls
    assert not any(m['type'] == 'ready' for m in channel.messages)
    assert [e[0] for e in hand.events][-3:] == ['software_zero', 'disable', 'close']


def test_worker_distinguishes_cancel_request_from_controller_disconnect():
    from modules.retargeting.gaia_sync import SyncCancelled, check_cancel
    class MessageChannel:
        def __init__(self, message):
            self.message = message
        def poll(self):
            message, self.message = self.message, None
            return message
    with pytest.raises(SyncCancelled, match='animation_window_closed'):
        check_cancel(MessageChannel(dict(type='cancel', reason='animation_window_closed')))
    with pytest.raises(SyncCancelled, match='控制进程连接断开'):
        check_cancel(MessageChannel(dict(type='disconnected')))


def test_cancel_records_origin_before_sending_stop(tmp_path):
    from modules.retargeting.gaia_sync import SyncSession, load_sync_trajectory
    data = load_sync_trajectory()
    session = SyncSession(dict(options(data['directory']), demo=True), tmp_path / 'run')
    channel = Channel(Clock())
    session.channel = channel
    session.cancel('animation_window_closed')
    session.cancel('coordinator_shutdown')
    events = [json.loads(line) for line in (session.log_dir / 'events.jsonl').read_text().splitlines()]
    assert events[0]['type'] == 'cancel_requested'
    assert events[0]['reason'] == 'animation_window_closed'
    assert channel.messages[0]['reason'] == 'animation_window_closed'
    assert channel.messages[-1]['reason'] == 'animation_window_closed'
    session._finish('cancelled', dict(error='cancelled'))
    assert json.loads((session.log_dir / 'result.json').read_text())['cancel_reason'] == 'animation_window_closed'


def test_cancel_during_home_finishes_home_wait_without_starting_trajectory(tmp_path):
    from modules.retargeting.gaia_sync import SyncCancelled
    ns, clock, hand, channel, path = lifecycle(tmp_path, cancel_at=52.)
    with pytest.raises(SyncCancelled):
        ns['run_hardware_sync'](options(path), channel, hand=hand, clock=clock, sleep=clock.sleep)
    assert not hand.calls
    zero = next(e for e in hand.events if e[0] == 'software_zero')
    assert zero[1] >= 60.  # Never interrupt mechanical homing with another motion.
    assert [e[0] for e in hand.events][-3:] == ['software_zero', 'disable', 'close']


def test_scheduler_uses_future_deadline_skips_overdue_frames_and_preserves_endpoint(tmp_path):
    from modules.retargeting.gaia_sync import load_sync_trajectory, replay_synchronized
    clock = Clock()
    hand = Hand(clock, delay=.08)
    channel = Channel(clock)
    path = bundle(tmp_path / 'trajectory', times=(0., .02, .04, .1, .2, .3),
                  valid=(True, True, True, True, True, False))
    data = load_sync_trajectory(path, require_animation=False)
    report = replay_synchronized(hand, data, 51., channel, clock=clock, sleep=clock.sleep)
    np.testing.assert_allclose([t for t, _ in hand.calls], [51., 51.08, 51.16, 51.24])
    assert report['skipped_late_frames'] == 1
    assert report['elapsed_s'] == pytest.approx(.32)
    frames = [m['index'] for m in channel.messages if m['type'] == 'frame']
    assert frames == [0, 2, 3, 4]


def test_cancel_during_playback_prevents_later_commands(tmp_path):
    from modules.retargeting.gaia_sync import load_sync_trajectory, replay_synchronized, SyncCancelled
    clock = Clock()
    hand = Hand(clock)
    channel = Channel(clock, cancel_at=51.15)
    data = load_sync_trajectory(bundle(tmp_path / 'trajectory'), require_animation=False)
    with pytest.raises(SyncCancelled):
        replay_synchronized(hand, data, 51., channel, clock=clock, sleep=clock.sleep)
    assert len(hand.calls) == 1


def test_reject_late_start_without_sending(tmp_path):
    from modules.retargeting.gaia_sync import load_sync_trajectory, replay_synchronized
    clock = Clock()
    hand = Hand(clock)
    data = load_sync_trajectory(bundle(tmp_path / 'trajectory'), require_animation=False)
    with pytest.raises(ValueError, match='起点|start'):
        replay_synchronized(hand, data, 49., Channel(clock), clock=clock, sleep=clock.sleep)
    assert not hand.calls


def test_live_validation_rejects_rendered_angles_different_from_sent_controls(tmp_path):
    from modules.retargeting.gaia_sync import load_sync_trajectory
    source = ROOT / 'output/retargeting/20261116_161749_948858866_gaia_right_ako'
    manifest = json.loads((source / 'manifest.json').read_text())
    with np.load(source / 'trajectory.npz') as bundle_:
        data = {k: bundle_[k] for k in bundle_.files}
    path = tmp_path / 'bad'
    path.mkdir()
    (path / 'manifest.json').write_text(json.dumps(manifest))
    data['angles'][0, manifest['joint_names'].index(manifest['control_names'][0])] += .1
    np.savez_compressed(path / 'trajectory.npz', **data)
    with pytest.raises(ValueError, match='动画|angles'):
        load_sync_trajectory(path)


def test_help_and_dry_run_from_outside_workspace(tmp_path):
    script = ROOT / 'workflow/retargeting/fzmotion_gaia_sync.py'
    for args in (['--help'], ['--dry-run']):
        result = subprocess.run([sys.executable, str(script), *args], cwd='/tmp',
                                text=True, capture_output=True, timeout=30)
        assert result.returncode == 0, result.stderr
        if '--dry-run' in args:
            report = json.loads(result.stdout)
            assert report['duration_s'] == pytest.approx(11.566059435)
            assert report['home_wait_s'] == 10.
            assert report['hardware_connected'] is False


def test_workflow_runs_dry_run_directly_in_selected_runtime(monkeypatch, capsys):
    from workflow import _runner
    from workflow.retargeting import fzmotion_gaia_sync
    def unexpected_relaunch(*args, **kwargs):
        pytest.fail('Already in the requested runtime; the workflow must own its main flow')
    monkeypatch.setattr(_runner, 'run_module', unexpected_relaunch)
    assert fzmotion_gaia_sync.main(['--python', sys.executable, '--dry-run']) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['valid_frames'] == 204
    assert report['hardware_connected'] is False
    assert report['duration_s'] == pytest.approx(11.566059435)


@pytest.mark.parametrize('interrupted', [False, True])
def test_workflow_draws_before_launch_and_cleans_up_on_exit(monkeypatch, interrupted, capsys):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from modules.visualization import gaia_sync
    from workflow.retargeting import fzmotion_gaia_sync as workflow
    events = []
    session = SimpleNamespace(log_dir=Path('/tmp/unused-sync-test'), state='prepared', result={})
    animation = SimpleNamespace(closed=False, figure=plt.figure())
    def draw(session_arg):
        assert session_arg is session
        events.append('draw')
        return animation
    def launch():
        events.append('launch')
        session.state = 'playing'
    def pause(seconds):
        events.append('wait_for_window_events')
        if interrupted:
            raise KeyboardInterrupt
        session.state = 'finished'
        animation.closed = True
    def shutdown():
        events.append('shutdown')
    animation.timer = SimpleNamespace(start=lambda: events.append('start_timer'))
    animation.close = lambda: events.append('close_animation')
    session.launch, session.shutdown = launch, shutdown
    session.cancel = lambda reason: events.append('cancel: ' + reason)
    monkeypatch.setattr(workflow, 'create_sync_session', lambda *args: session)
    monkeypatch.setattr(gaia_sync, 'open_frozen_animation', draw)
    monkeypatch.setattr(plt, 'pause', pause)
    assert workflow.main(['--python', sys.executable, '--demo']) == (130 if interrupted else 0)
    assert events[:4] == ['draw', 'launch', 'start_timer', 'wait_for_window_events']
    assert 'close_animation' in events and events[-1] == 'shutdown'
    assert not plt.fignum_exists(animation.figure.number)


def test_legacy_module_dry_run_still_works_outside_workspace():
    import os
    result = subprocess.run([sys.executable, '-m', 'modules.retargeting.gaia_sync', '--dry-run'],
                            cwd='/tmp', env=dict(os.environ, PYTHONPATH=str(ROOT)),
                            text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['hardware_connected'] is False


def test_external_view_stays_frozen_and_uses_last_sent_pose():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from modules.visualization.fzmotion_gaia import TrajectoryView
    path = ROOT / 'output/retargeting/20261116_161749_948858866_gaia_right_ako'
    viewer = TrajectoryView(path, external_control=True)
    try:
        viewer.toggle()
        viewer.key(SimpleNamespace(key='right'))
        viewer.seek(5.)
        viewer.tick()
        assert viewer.index == 0 and not viewer.playing
        assert not viewer.slider.active and not viewer.speed.active
        viewer.update(20, robot_index=0)
        np.testing.assert_allclose(viewer.mjdata.qpos[viewer.addresses], viewer.data['angles'][0])
        assert viewer.index == 20
    finally:
        viewer.timer.stop()
        plt.close(viewer.figure)


def test_real_cross_runtime_demo_completes_without_sdk(tmp_path):
    command = [sys.executable, str(ROOT / 'workflow/retargeting/fzmotion_gaia_sync.py'),
               '--demo', '--headless', '--diagnostics', '--log-dir', str(tmp_path / 'run')]
    result = subprocess.run(command, cwd='/tmp', text=True, capture_output=True, timeout=45)
    assert result.returncode == 0, result.stderr
    report = json.loads((tmp_path / 'run/result.json').read_text())
    assert report['state'] == 'finished'
    assert report['demo'] is True
    assert report['result']['duration_s'] == pytest.approx(11.566059435)
    assert report['result']['sent_frames'] > 0
    messages = [json.loads(line) for line in (tmp_path / 'run/events.jsonl').read_text().splitlines()]
    ready = next(i for i, m in enumerate(messages) if m['type'] == 'ready')
    armed = next(i for i, m in enumerate(messages) if m['type'] == 'armed')
    first = next(i for i, m in enumerate(messages) if m['type'] == 'frame')
    assert ready < armed < first
    assert messages[first]['sent_at'] >= messages[armed]['started']
    assert not any(m['type'] == 'diagnostic' for m in messages)


def test_cancel_preparing_worker_waits_for_home_then_cleans_up(tmp_path):
    import time
    from modules.retargeting.gaia_sync import SyncSession, load_sync_trajectory
    data = load_sync_trajectory()
    opts = options(data['directory'])
    opts.update(demo=True, home_wait=.2, hashes=data['hashes'])
    session = SyncSession(opts, tmp_path / 'run')
    session.launch()
    import os
    assert os.getpgid(session.process.pid) != os.getpgrp()
    deadline = time.monotonic() + 10.
    while session.stage != 'homing' and time.monotonic() < deadline:
        session.poll()
        time.sleep(.01)
    assert session.stage == 'homing'
    session.shutdown()
    assert session.process.poll() is not None
    report = json.loads((tmp_path / 'run/result.json').read_text())
    assert report['state'] == 'cancelled'
    assert session.last_frame is None


def test_homing_failure_preserves_primary_error_and_reports_cleanup_failure(tmp_path):
    ns, clock, hand, channel, path = lifecycle(tmp_path, fail_at=1)
    hand.hand_zero = lambda: False
    with pytest.raises(RuntimeError, match='位置指令发送失败') as failure:
        ns['run_hardware_sync'](options(path), channel, hand=hand, clock=clock, sleep=clock.sleep)
    assert failure.value.cleanup_errors == ['software_zero: 结束软件回零发送失败']
    assert [e[0] for e in hand.events][-2:] == ['disable', 'close']


def test_keyboard_interrupt_during_home_does_not_issue_competing_zero(tmp_path):
    ns, clock, hand, channel, path = lifecycle(tmp_path)
    interrupted = False
    def sleep(seconds):
        nonlocal interrupted
        clock.sleep(seconds)
        if not interrupted and clock() >= 52.:
            interrupted = True
            raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        ns['run_hardware_sync'](options(path), channel, hand=hand, clock=clock, sleep=sleep)
    assert not hand.calls
    software_zero = next(event for event in hand.events if event[0] == 'software_zero')
    assert software_zero[1] == pytest.approx(60.)
    assert hand.events[-1][0] == 'close'


def test_coordinator_error_keeps_later_worker_cleanup_errors(tmp_path):
    import socket
    import time
    from modules.retargeting.gaia_sync import SyncSession, JsonChannel, load_sync_trajectory
    data = load_sync_trajectory()
    session = SyncSession(options(data['directory']), tmp_path / 'run')
    left, right = socket.socketpair()
    session.channel = JsonChannel(left)
    worker = JsonChannel(right)
    try:
        worker.send(dict(type='armed', started=0.))
        deadline = time.monotonic() + 2.
        while session.state != 'failed' and time.monotonic() < deadline:
            session.poll()
            time.sleep(.005)
        assert session.state == 'failed'
        worker.send(dict(type='cancelled', error='cancelled', cleanup_errors=['disable: failed']))
        while session.result.get('cleanup_errors') != ['disable: failed'] and time.monotonic() < deadline:
            session.poll()
            time.sleep(.005)
        report = json.loads((tmp_path / 'run/result.json').read_text())
        assert report['cleanup_errors'] == ['disable: failed']
        assert report['error'] == '硬件起点与动画不一致'
    finally:
        session.channel.close()
        worker.close()


def test_viewer_freezes_preparation_then_tracks_sent_pose_on_shared_clock(tmp_path, monkeypatch):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from modules.retargeting.gaia_sync import SyncSession, load_sync_trajectory
    from modules.visualization import gaia_sync
    data = load_sync_trajectory()
    session = SyncSession(options(data['directory']), tmp_path / 'run')
    gui = gaia_sync.SynchronizedView(session)
    try:
        session.stage = 'homing'
        gui.tick()
        assert gui.viewer.index == 0
        session.started, session.last_frame = 50., 0
        session.state = session.stage = 'playing'
        monkeypatch.setattr(gaia_sync.time, 'monotonic', lambda: 55.)
        gui.tick()
        assert gui.viewer.index == 0
        assert gui.viewer.slider.val == 0.
        np.testing.assert_allclose(gui.viewer.mjdata.qpos[gui.viewer.addresses], gui.viewer.data['angles'][0])
        assert 'shared time 5.000 s' in gui.stage_text.get_text()
        monkeypatch.setattr(gaia_sync.time, 'monotonic', lambda: 65.)
        gui.tick()
        assert gui.viewer.index == 0 and gui.viewer.slider.val == 0.
        session.last_frame = 20
        gui.tick()
        assert gui.viewer.index == 20
        assert gui.viewer.slider.val == pytest.approx(data['times'][20])
        session.stage = 'homing'
    finally:
        gui.close()
        plt.close(gui.figure)


def test_worker_rejects_changed_trajectory_before_connecting(tmp_path):
    ns, clock, hand, channel, path = lifecycle(tmp_path)
    opts = options(path)
    opts['trajectory_sha256'] = 'invalid'
    with pytest.raises(ValueError, match='哈希'):
        ns['run_hardware_sync'](opts, channel, hand=hand, clock=clock, sleep=clock.sleep)
    assert not hand.events


def test_live_runtime_finds_sdk_without_importing_it():
    from modules.retargeting.gaia_sync import resolve_hardware_python
    interpreter, info = resolve_hardware_python()
    assert info['sdk_available'] is True
    assert info['sdk_origin'].endswith('.so') or info['sdk_origin'].endswith('.py')
    result = subprocess.run([str(interpreter), '-c',
                             'import importlib.util,sys; assert importlib.util.find_spec("hand"); '
                             'assert "hand" not in sys.modules'], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_missing_sdk_rejected_before_worker_or_gui_launch(tmp_path):
    import venv
    from modules.retargeting.gaia_sync import resolve_hardware_python
    env = tmp_path / 'no-sdk'
    venv.EnvBuilder(with_pip=False, symlinks=True).create(env)
    with pytest.raises(RuntimeError, match='hand.*hardware-python|hardware-python.*hand'):
        resolve_hardware_python(env / 'bin/python')


def test_worker_failure_reason_shown_on_window_and_terminal(tmp_path, capsys):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from modules.retargeting.gaia_sync import SyncSession, load_sync_trajectory
    from modules.visualization.gaia_sync import SynchronizedView
    data = load_sync_trajectory()
    opts = dict(options(data['directory']), demo=True)
    session = SyncSession(opts, tmp_path / 'run')
    gui = SynchronizedView(session)
    try:
        session._finish('failed', dict(error="No module named 'hand'"))
        gui.tick()
        assert "No module named 'hand'" in gui.stage_text.get_text()
        assert "No module named 'hand'" in capsys.readouterr().err
    finally:
        gui.close()
        plt.close(gui.figure)


def test_sync_draw_updates_pixels_without_full_figure_redraws(tmp_path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from modules.retargeting.gaia_sync import SyncSession, load_sync_trajectory
    from modules.visualization.gaia_sync import SynchronizedView
    data = load_sync_trajectory()
    session = SyncSession(dict(options(data['directory']), demo=True), tmp_path / 'run')
    gui = SynchronizedView(session)
    full_draws = []
    try:
        gui.figure.canvas.draw()
        gui.figure.canvas.mpl_connect('draw_event', lambda _: full_draws.append(True))
        before = np.asarray(gui.figure.canvas.buffer_rgba()).copy()
        import time
        session.started = time.monotonic() - 4.
        session.state = session.stage = 'playing'
        session.last_frame = 70
        gui.tick()
        after = np.asarray(gui.figure.canvas.buffer_rgba()).copy()
        assert not full_draws, 'A normal sync frame must reuse the static background'
        assert np.count_nonzero(before != after) > 1000
        assert sum(len(t) for _, t, _ in gui.viewer.meshes) < 6000
        events = [json.loads(line) for line in (tmp_path / 'run/events.jsonl').read_text().splitlines()]
        displayed = [event for event in events if event['type'] == 'display']
        assert displayed[-1]['command_index'] == 70
        assert displayed[-1]['render_ms'] > 0
    finally:
        gui.close()
        plt.close(gui.figure)


def test_display_mesh_budget_preserves_geometry_bounds_and_fk():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from modules.visualization.fzmotion_gaia import TrajectoryView
    path = ROOT / 'output/retargeting/20261116_161749_948858866_gaia_right_ako'
    full = TrajectoryView(path, external_control=True)
    fast = TrajectoryView(path, external_control=True, mesh_max_vertices=128)
    try:
        for (_, old, _), (_, new, _) in zip(full.meshes, fast.meshes):
            np.testing.assert_allclose(new.reshape(-1, 3).min(0), old.reshape(-1, 3).min(0), atol=1e-8)
            np.testing.assert_allclose(new.reshape(-1, 3).max(0), old.reshape(-1, 3).max(0), atol=1e-8)
        np.testing.assert_allclose(fast.mjdata.site_xpos, full.mjdata.site_xpos, atol=1e-12)
        fast.update(20, redraw=False)
    finally:
        plt.close(full.figure)
        plt.close(fast.figure)


def test_diagnostics_capture_device_state_outside_playback(tmp_path):
    ns, clock, hand, channel, path = lifecycle(tmp_path)
    def status(motor_id, sync, timeout):
        assert sync is True and 0 < timeout <= .5
        return {'motor_id': motor_id, 'online': True, 'fsm_state': 7, 'error_code': 0}
    def positions(sync, timeout):
        assert sync is True
        return np.zeros(16)
    hand.get_motor_status = status
    hand.get_joint_positions = positions
    ns['run_hardware_sync'](dict(options(path), diagnostics=True), channel,
                            hand=hand, clock=clock, sleep=clock.sleep)
    snapshots = [m for m in channel.messages if m['type'] == 'diagnostic']
    assert [m['stage'] for m in snapshots] == [
        'before_homing', 'after_homing', 'after_lpf', 'after_enable', 'before_software_zero']
    after_enable = snapshots[3]
    assert len(after_enable['motor_status']) == 16
    assert after_enable['motor_status']['1']['fsm_state'] == 7
    assert after_enable['joint_positions_rad'] == [0.] * 16
    assert after_enable['errors'] == []
    frames = [m for m in channel.messages if m['type'] == 'frame']
    assert after_enable['observed_at'] <= frames[0]['observed_at']
    assert snapshots[-1]['observed_at'] >= frames[-1]['observed_at']


def test_diagnostic_read_failure_does_not_prevent_cleanup(tmp_path):
    ns, clock, hand, channel, path = lifecycle(tmp_path, fail_at=1)
    def unavailable(**kwargs):
        raise RuntimeError('device did not reply')
    hand.get_motor_status = hand.get_joint_positions = unavailable
    with pytest.raises(RuntimeError, match='电机未就绪'):
        ns['run_hardware_sync'](dict(options(path), diagnostics=True), channel,
                                hand=hand, clock=clock, sleep=clock.sleep)
    snapshots = [m for m in channel.messages if m['type'] == 'diagnostic']
    assert snapshots and all(m['errors'] for m in snapshots)
    assert [e[0] for e in hand.events][-3:] == ['software_zero', 'disable', 'close']


def test_diagnostics_preserve_missing_and_nonfinite_feedback():
    from modules.retargeting.gaia_sync import capture_hardware_diagnostics
    hand = SimpleNamespace(
        get_motor_status=lambda **kwargs: {},
        get_joint_positions=lambda **kwargs: np.full(16, np.nan))
    channel = Channel(Clock())
    capture_hardware_diagnostics(hand, 'after_enable', channel)
    snapshot = channel.messages[0]
    assert snapshot['motor_status']['1'] == {}
    assert snapshot['joint_positions_rad'] == [None] * 16
    assert any('motor 1:' in e for e in snapshot['errors'])
    json.dumps(snapshot, allow_nan=False)


class QueuedDriver:
    """Model dequeue-before-execute: an empty queue can still have an active send."""
    def __init__(self):
        self.pending = []
        self.writes = []

    def get_queue_status(self):
        return dict(command_queue_size=len(self.pending), response_queue_size=0, receive_buffer_size=0)

    def _execute_command(self, command):
        for frame in command:
            self._send_raw(frame)

    def _send_raw(self, frame):
        self.writes.append(frame)

    def clear_receive_buffer(self):
        pass

    def clear_response_queue(self):
        pass


def test_initialization_refuses_stale_position_commands_before_connect():
    from modules.retargeting.gaia_sync import monitor_sdk_transport
    clock = Clock()
    driver = QueuedDriver()
    driver.pending.append([b'\x55\xab' + bytes(18)])
    hand = SimpleNamespace(_hand_instance=driver)
    with pytest.raises(RuntimeError, match='待发命令'):
        monitor_sdk_transport(hand, Channel(clock), clock=clock)
    assert not driver.writes


def test_transport_blocks_position_frames_until_playback_phase():
    from modules.retargeting.gaia_sync import monitor_sdk_transport
    clock = Clock()
    driver = QueuedDriver()
    trace = monitor_sdk_transport(SimpleNamespace(_hand_instance=driver), Channel(clock), clock=clock)
    trace['phase'] = 'homing'
    with pytest.raises(RuntimeError, match='禁止.*位置'):
        driver._execute_command([b'\x55\xab' + bytes(18)])
    assert not driver.writes


def test_transport_waits_for_both_broadcast_writes_and_propagates_send_failure():
    from modules.retargeting.gaia_sync import monitor_sdk_transport, wait_for_sdk_commands
    clock = Clock()
    channel = Channel(clock)
    driver = QueuedDriver()
    trace = monitor_sdk_transport(SimpleNamespace(_hand_instance=driver), channel, clock=clock)
    trace['phase'] = 'playing'
    driver.pending.append([b'\x55\xab' + bytes(18), b'\x55\xac' + bytes(18)])
    def sleep(seconds):
        clock.sleep(seconds)
        if driver.pending:
            driver._execute_command(driver.pending.pop(0))
    wait_for_sdk_commands(trace, channel, position_writes=2, clock=clock, sleep=sleep)
    assert len(driver.writes) == 2
    assert trace['position_writes'] == 2
    assert len([m for m in channel.messages if m['type'] == 'hardware_tx']) == 2

    failed = QueuedDriver()
    def write_error(frame):
        raise OSError('CAN transmit failed')
    failed._send_raw = write_error
    bad_trace = monitor_sdk_transport(SimpleNamespace(_hand_instance=failed), channel, clock=clock)
    bad_trace['phase'] = 'playing'
    with pytest.raises(OSError):
        failed._execute_command([b'\x55\xab' + bytes(18)])
    with pytest.raises(RuntimeError, match='CAN transmit failed'):
        wait_for_sdk_commands(bad_trace, channel, clock=clock, sleep=clock.sleep)


def test_empty_queue_does_not_mean_inflight_send_completed():
    import threading
    from modules.retargeting.gaia_sync import monitor_sdk_transport, wait_for_sdk_commands
    driver = QueuedDriver()
    entered, release, done = threading.Event(), threading.Event(), threading.Event()
    def blocked_write(frame):
        entered.set()
        assert release.wait(2.)
    driver._send_raw = blocked_write
    channel = Channel(Clock())
    trace = monitor_sdk_transport(SimpleNamespace(_hand_instance=driver), channel)
    trace['phase'] = 'playing'
    sender = threading.Thread(target=driver._execute_command, args=([b'\x55\xab' + bytes(18)],))
    sender.start()
    assert entered.wait(1.)
    def wait():
        wait_for_sdk_commands(trace, channel)
        done.set()
    waiter = threading.Thread(target=wait)
    waiter.start()
    try:
        assert driver.get_queue_status()['command_queue_size'] == 0
        assert not done.wait(.02), 'Dequeuing a command must not publish completion'
    finally:
        release.set()
        sender.join(timeout=2.)
        waiter.join(timeout=2.)
    assert done.is_set()


def test_lifecycle_publishes_progress_only_after_async_sdk_transmission(tmp_path):
    ns, clock, hand, channel, path = lifecycle(tmp_path)
    def enqueue_positions(positions, speed, use_broadcast):
        success = Hand.move_joints_pos(hand, positions, speed, use_broadcast)
        if success:
            hand._hand_instance.pending.append([b'\x55\xab' + bytes(18), b'\x55\xac' + bytes(18)])
        return success
    hand.move_joints_pos = enqueue_positions
    def sleep(seconds):
        clock.sleep(seconds)
        if hand._hand_instance.pending:
            hand._hand_instance._execute_command(hand._hand_instance.pending.pop(0))
    ns['run_hardware_sync'](options(path), channel, hand=hand, clock=clock, sleep=sleep)
    frames = [m for m in channel.messages if m['type'] == 'frame']
    assert len(frames) == 3
    assert all(m['transport_confirmed'] and not m['device_confirmed'] for m in frames)
    assert all(m['sent_at'] > m['queued_at'] for m in frames)
    first_frame = channel.messages.index(frames[0])
    sent_before_progress = [m for m in channel.messages[:first_frame]
                            if m['type'] == 'hardware_tx' and m['position']]
    assert len(sent_before_progress) == 2


def test_live_coordinator_rejects_sdk_acceptance_without_transport_confirmation(tmp_path):
    from modules.retargeting.gaia_sync import SyncSession, load_sync_trajectory
    data = load_sync_trajectory()
    session = SyncSession(options(data['directory']), tmp_path / 'run')
    class Incoming:
        def __init__(self):
            self.messages = [dict(type='frame', index=0, sent_at=51., transport_confirmed=False)]
        def poll(self):
            return self.messages.pop(0) if self.messages else None
        def send(self, message):
            pass
    session.channel, session.started = Incoming(), 50.
    session.poll()
    assert session.state == 'failed'
    assert session.last_frame is None
    assert session.cancel_reason == 'invalid_frame'
