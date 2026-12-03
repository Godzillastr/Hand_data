"""SDK sender contracts; only fake hands and clocks, never real devices."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'notebooks/replay_gaia_ako.py'
NAMES = [f'right_{finger}_joint_{i}'
         for finger, count in [('thumb', 4), ('index', 3), ('middle', 3), ('ring', 3), ('little', 3)]
         for i in range(1, count + 1)]


def sender():
    assert SCRIPT.is_file(), 'notebooks/replay_gaia_ako.py has not been implemented'
    spec = importlib.util.spec_from_file_location('gaia_ako_sender', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def bundle(path, times=(0., .1, .2, .3), valid=(True, False, True, True)):
    path.mkdir()
    # Reverse persisted order to catch accidental slicing/order assumptions.
    names = list(reversed(NAMES))
    controls = np.stack([np.arange(16) * .01 + .02 * i for i in range(len(times))])
    mask = np.asarray(valid)
    controls[~mask] = np.nan
    manifest = dict(handedness='right', units={'angle': 'rad', 'time': 's'},
                    control_names=names, joint_names=names, joint_limits_rad=[[-1, 1]] * 16)
    (path / 'manifest.json').write_text(json.dumps(manifest))
    np.savez(path / 'trajectory.npz', times=times, controls=controls, valid=mask,
             frame_numbers=np.arange(len(times)) + 100)
    return path


class Clock:
    def __init__(self):
        self.now = 50.

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        assert seconds >= 0
        self.now += seconds


class Hand:
    def __init__(self, clock, delay=0., fail_at=None):
        self.clock, self.delay, self.fail_at = clock, delay, fail_at
        self.calls = []
        self.events = []
        self.hand_type = SimpleNamespace(value='GaiaHand20')
        self.hand_side = SimpleNamespace(value='right')
        self._hand_instance = SimpleNamespace(_send_raw=self.send_raw)

    def send_raw(self, frame):
        self.events.append(('mechanical_zero', self.clock(), frame))

    def hand_zero(self):
        self.events.append(('software_zero', self.clock()))
        return True

    def is_connected(self):
        return True

    def move_joints_pos(self, positions, speed, use_broadcast):
        assert speed == 1 and use_broadcast is True
        assert isinstance(positions, list) and len(positions) == 16
        assert np.isfinite(positions).all()
        self.calls.append((self.clock(), positions))
        self.events.append(('position', self.clock()))
        self.clock.now += self.delay
        return len(self.calls) != self.fail_at


def test_reorders_sdk_active_joints_by_name_and_preserves_radians(tmp_path):
    module = sender()
    trajectory = module.load_trajectory(bundle(tmp_path / 'input'))
    np.testing.assert_allclose(trajectory['positions'][0], np.arange(15, -1, -1) * .01)
    assert trajectory['duration_s'] == pytest.approx(.3)
    assert trajectory['valid'].tolist() == [True, False, True, True]


def test_absolute_deadlines_hold_invalid_samples_and_do_not_accumulate_sdk_time(tmp_path):
    module = sender()
    clock = Clock()
    hand = Hand(clock, delay=.01)
    result = module.replay_on_hand(hand, bundle(tmp_path / 'input'), clock=clock, sleep=clock.sleep)
    np.testing.assert_allclose([t - 50 for t, _ in hand.calls], [0., .2, .3], atol=1e-12)
    assert result['sent_frames'] == 3 and result['invalid_frames'] == 1
    assert result['duration_s'] == pytest.approx(.3)
    assert result['elapsed_s'] == pytest.approx(.31)


def test_slow_sdk_skips_superseded_commands_without_extending_timeline(tmp_path):
    module = sender()
    clock = Clock()
    hand = Hand(clock, delay=.08)
    path = bundle(tmp_path / 'input', times=(0., .02, .04, .10, .20), valid=(True,) * 5)
    result = module.replay_on_hand(hand, path, clock=clock, sleep=clock.sleep)
    np.testing.assert_allclose([t - 50 for t, _ in hand.calls], [0., .08, .16, .24], atol=1e-12)
    assert result['skipped_late_frames'] == 1
    # Last call cannot beat SDK latency; no extra sleep adds .20 seconds again.
    assert result['elapsed_s'] == pytest.approx(.32)


def test_trailing_invalid_frames_still_keep_original_end_time(tmp_path):
    module = sender()
    clock = Clock()
    hand = Hand(clock)
    result = module.replay_on_hand(hand, bundle(tmp_path / 'input', valid=(True, True, False, False)),
                                   clock=clock, sleep=clock.sleep)
    assert len(hand.calls) == 2
    assert result['elapsed_s'] == pytest.approx(.3)


def test_sdk_failure_stops_before_any_following_command(tmp_path):
    module = sender()
    clock = Clock()
    hand = Hand(clock, fail_at=1)
    with pytest.raises(RuntimeError, match='发送失败'):
        module.replay_on_hand(hand, bundle(tmp_path / 'input'), clock=clock, sleep=clock.sleep)
    assert len(hand.calls) == 1
    assert hand.events[-1][0] == 'position'


def notebook_environment(tmp_path, clock, hand):
    module = sender()
    notebook = json.loads((ROOT / 'notebooks/replay_gaia_ako.ipynb').read_text())
    cells = {c['id']: ''.join(c['source']) for c in notebook['cells'] if c['cell_type'] == 'code'}
    def unexpected_input(prompt):
        raise AssertionError('固定延时方案不应再要求手动确认')
    env = dict(hand=hand, time=SimpleNamespace(sleep=clock.sleep), json=json,
               input=unexpected_input,
               TRAJECTORY=bundle(tmp_path / 'input'),
               replay_on_hand=lambda hand, path: module.replay_on_hand(hand, path, clock=clock, sleep=clock.sleep))
    exec(cells['mechanical-zero-definition'], env)
    exec(cells['homing-waits'], env)
    env['time'] = SimpleNamespace(sleep=clock.sleep)
    return cells, env


def test_mechanical_zero_function_itself_waits_six_seconds(tmp_path):
    clock = Clock()
    hand = Hand(clock)
    cells, env = notebook_environment(tmp_path, clock, hand)
    env['hand_mechanical_zero'](hand)
    assert [event[0] for event in hand.events] == ['mechanical_zero']
    assert clock.now == pytest.approx(56.)


def test_python_sender_sends_positions_only_without_hidden_homing(tmp_path):
    module = sender()
    clock = Clock()
    hand = Hand(clock)
    result = module.replay_on_hand(hand, bundle(tmp_path / 'input'), clock=clock, sleep=clock.sleep)
    assert [event[0] for event in hand.events] == ['position', 'position', 'position']
    assert clock.now == pytest.approx(50.3)
    assert result['elapsed_s'] == pytest.approx(.3)


def test_notebook_explicit_mechanical_zero_then_timeline_then_software_zero(tmp_path):
    clock = Clock()
    hand = Hand(clock)
    cells, env = notebook_environment(tmp_path, clock, hand)
    exec(cells['mechanical-zero-start'], env)
    exec(cells['timed-send-and-software-zero'], env)
    assert [event[0] for event in hand.events] == ['mechanical_zero', 'position', 'position', 'position', 'software_zero']
    assert hand.events[0][2] == bytes.fromhex('55 AA 00 14 FE 00 00 00 00 00 00 00 00 00 03 00 2D EF 00 00')
    assert hand.events[0][1] == pytest.approx(50.)
    assert hand.events[-1][1] == pytest.approx(56.3)
    assert clock.now == pytest.approx(58.3)
    assert env['result']['elapsed_s'] == pytest.approx(.3)


def test_software_zero_wait_is_configurable_and_outside_trajectory_clock(tmp_path):
    clock = Clock()
    hand = Hand(clock)
    cells, env = notebook_environment(tmp_path, clock, hand)
    env.update(SOFTWARE_ZERO_WAIT=3.)
    exec(cells['mechanical-zero-start'], env)
    exec(cells['timed-send-and-software-zero'], env)
    assert hand.calls[0][0] == pytest.approx(56.)
    assert env['result']['elapsed_s'] == pytest.approx(.3)
    assert clock.now == pytest.approx(59.3)


def test_base_exception_interrupt_after_start_still_calls_software_zero(tmp_path):
    clock = Clock()
    hand = Hand(clock)
    class PlaybackInterrupted(BaseException):
        """Exercise the notebook's interruption path without signaling the runner."""
    def interrupt(*args, **kwargs):
        raise PlaybackInterrupted
    hand.move_joints_pos = interrupt
    cells, env = notebook_environment(tmp_path, clock, hand)
    exec(cells['mechanical-zero-start'], env)
    with pytest.raises(PlaybackInterrupted):
        exec(cells['timed-send-and-software-zero'], env)
    assert [event[0] for event in hand.events] == ['mechanical_zero', 'software_zero']
    env.clear()


@pytest.mark.parametrize('bad', ['unit', 'side', 'names', 'nan', 'bounds', 'time'])
def test_bad_trajectory_rejected_before_sending(tmp_path, bad):
    module = sender()
    path = bundle(tmp_path / 'input')
    manifest = json.loads((path / 'manifest.json').read_text())
    if bad == 'unit':
        manifest['units']['angle'] = 'deg'
    elif bad == 'side':
        manifest['handedness'] = 'left'
    elif bad == 'names':
        manifest['control_names'][0] = manifest['control_names'][1]
    (path / 'manifest.json').write_text(json.dumps(manifest))
    if bad in ('nan', 'bounds', 'time'):
        with np.load(path / 'trajectory.npz') as z:
            data = {k: z[k] for k in z.files}
        if bad == 'nan':
            data['controls'][0, 0] = np.nan
        elif bad == 'bounds':
            data['controls'][0, 0] = 5.
        else:
            data['times'][1] = data['times'][0]
        np.savez(path / 'trajectory.npz', **data)
    clock = Clock()
    hand = Hand(clock)
    with pytest.raises(ValueError):
        module.replay_on_hand(hand, path, clock=clock, sleep=clock.sleep)
    assert not hand.calls


def test_dry_run_cli_works_outside_project_without_importing_hardware(tmp_path):
    path = bundle(tmp_path / 'input')
    result = subprocess.run([sys.executable, str(SCRIPT), '--trajectory', str(path), '--dry-run'],
                            cwd='/tmp', text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report['duration_s'] == pytest.approx(.3)
    assert report['valid_frames'] == 3


def test_disconnected_hand_is_rejected_without_any_position_command(tmp_path):
    module = sender()
    clock = Clock()
    hand = Hand(clock)
    hand.is_connected = lambda: False
    with pytest.raises(RuntimeError, match='未连接'):
        module.replay_on_hand(hand, bundle(tmp_path / 'input'), clock=clock, sleep=clock.sleep)
    assert not hand.calls


def test_standalone_send_failure_disables_and_closes_its_own_connection(tmp_path, monkeypatch):
    module = sender()
    clock = Clock()

    class OwnedHand(Hand):
        def __init__(self):
            super().__init__(clock, fail_at=1)
            self.enabled = False
            self.closed = False

        def connect(self):
            return True

        def config_pos_lpf_lv(self, device_id, level):
            return True

        def enable_all_motors_broadcast(self, enabled):
            self.enabled = enabled
            return True

        def close(self):
            self.closed = True

    hand = OwnedHand()
    monkeypatch.setitem(sys.modules, 'hand', SimpleNamespace(create_hand=lambda *a, **kw: hand))
    monkeypatch.setitem(sys.modules, 'hand.utils.serial_utils',
                        SimpleNamespace(auto_detect_gaia_ports=lambda: {'right': 'fake-port'}))
    monkeypatch.setattr(module.time, 'sleep', clock.sleep)
    monkeypatch.setattr(module.time, 'perf_counter', clock)
    assert module.main(['--trajectory', str(bundle(tmp_path / 'input'))]) == 1
    assert len(hand.calls) == 1
    assert hand.closed and not hand.enabled
