"""Externally controlled AKO viewer; no SDK calls in the GUI thread."""
import time

import numpy as np

from modules.visualization.fzmotion_gaia import TrajectoryView


STAGES = dict(prepared='Prepared / animation frozen', connecting='Connecting / animation frozen',
              homing='Mechanical zero / animation frozen', enabling='Enabling / animation frozen',
              homing_skipped='Mechanical zero skipped / animation frozen',
              checking_motors='Checking motor feedback / animation frozen',
              waiting_start='Ready / waiting for shared start', playing='Command playback / motor arrival unverified',
              software_zero='Playback frozen / software zero and cleanup', finished='Finished / hardware closed',
              failed='FAILED / see run logs', cancelled='Cancelled / hardware cleanup finished',
              forced_termination='Worker unresponsive / cleanup NOT confirmed')


class _BlitRenderer:
    """Reuse static axes; preserve 3D projection/depth and redraw after resize/rotation."""
    def __init__(self, figure, artists):
        self.figure = figure
        self.canvas = figure.canvas
        self.artists = artists
        self.background = None
        self.enabled = self.canvas.supports_blit
        if self.enabled:
            for artist in artists:
                artist.set_animated(True)
            self.canvas.mpl_connect('draw_event', self._on_draw)

    def _draw_artists(self):
        groups = {}
        for artist in self.artists:
            groups.setdefault(artist.axes, []).append(artist)
        for axes, artists in groups.items():
            projected = [artist for artist in artists if hasattr(artist, 'do_3d_projection')]
            projected.sort(key=lambda artist: artist.do_3d_projection(), reverse=True)
            flat = [artist for artist in artists if not hasattr(artist, 'do_3d_projection')]
            owner = axes if axes is not None else self.figure
            for artist in projected + flat:
                owner.draw_artist(artist)

    def _on_draw(self, event):
        if event.canvas is self.canvas:
            self.background = self.canvas.copy_from_bbox(self.figure.bbox)
            self._draw_artists()

    def render(self):
        if not self.enabled or self.background is None:
            self.canvas.draw_idle()
            return
        self.canvas.restore_region(self.background)
        self._draw_artists()
        self.canvas.blit(self.figure.bbox)


class SynchronizedView:
    def __init__(self, session):
        self.session = session
        self.viewer = TrajectoryView(session.trajectory['directory'], external_control=True,
                                     mesh_max_vertices=128)
        self.figure = self.viewer.figure
        self.figure.canvas.manager.set_window_title('Gaia hardware + AKO animation synchronization')
        self.viewer.button.label.set_text('Sync / no seeking')
        label = 'DEMO / VIRTUAL HAND / NO HARDWARE' if session.options.get('demo') else 'LIVE / GAIA RIGHT HAND'
        self.figure.text(.5, .895, label, ha='center', fontsize=10, color='#b54032')
        self.stage_text = self.figure.text(.5, .01, '', ha='center', fontsize=10)
        self.viewer.slider.eventson = False
        self.viewer.slider.drawon = False
        self.renderer = _BlitRenderer(self.figure,
            [artist for _, _, artist in self.viewer.meshes]
            + [line for _, line in self.viewer.source_lines]
            + [self.viewer.target_layer, self.viewer.robot_layer, self.viewer.status, self.stage_text,
               self.viewer.slider.poly, self.viewer.slider._handle, self.viewer.slider.valtext])
        self.last_indices = None
        self.last_stage = None
        self.closed = False
        self.timer = self.figure.canvas.new_timer(interval=10)
        self.timer.add_callback(self.tick)
        self.figure.canvas.mpl_connect('close_event', self.close)
        self.tick()

    def tick(self):
        session = self.session
        try:
            render_started = time.perf_counter()
            pose_changed = False
            session.poll()
            elapsed = max(0., min(time.monotonic() - session.started, session.trajectory['duration_s'])) if session.started else 0.
            if session.last_frame is not None:
                # 时钟只用于状态文字；没有新发送进度时，两栏和滑块都必须保持。
                index = session.last_frame
                sample_time = float(session.trajectory['times'][index])
                pair = (index, session.last_frame)
                if pair != self.last_indices:
                    self.viewer.update(index, robot_index=session.last_frame, redraw=False)
                    self.viewer.status.set_text(
                        f'{session.trajectory["times"][index]:.3f} s  |  '
                        f'source frame {session.trajectory["frame_numbers"][index]}  |  '
                        f'last sent source frame {session.trajectory["frame_numbers"][session.last_frame]}'
                        + (' | INVALID observation / holding command' if not session.trajectory['valid'][index] else ''))
                    self.last_indices = pair
                    self.viewer.slider.set_val(sample_time)
                    pose_changed = True
            text = STAGES.get(session.stage, session.stage)
            if session.state in ('failed', 'forced_termination'):
                text += ' | ' + str(session.last_message.get('error', 'unknown error'))
                self.stage_text.set_color('#b54032')
            if session.started is not None:
                text += f' | shared time {elapsed:.3f} s'
            if session.last_frame is not None:
                frame = session.trajectory['frame_numbers'][session.last_frame]
                text += f' | last sent source frame {frame}'
            self.stage_text.set_text(text)
            stage_key = (session.state, session.stage, session.last_message.get('error'))
            if pose_changed or stage_key != self.last_stage:
                self.renderer.render()
                self.last_stage = stage_key
            if pose_changed:
                completed = time.monotonic()
                session._record(dict(type='display', source_index=index, command_index=session.last_frame,
                                     render_ms=(time.perf_counter() - render_started) * 1000,
                                     rendered_at=completed,
                                     command_age_s=completed - session.started - float(session.trajectory['times'][session.last_frame])))
        except (OSError, ValueError, RuntimeError, KeyError) as exc:
            session._finish('failed', dict(error=str(exc)))
            session.cancel('animation_error: ' + str(exc))
            self.stage_text.set_text(f'FAILED / {exc}')
            self.timer.stop()
        if session.state in session.TERMINAL:
            self.timer.stop()

    def close(self, _event=None):
        self.closed = True
        self.timer.stop()
        if self.session.state not in self.session.TERMINAL:
            self.session.cancel('animation_window_closed' if _event is not None else 'animation_cleanup')


def open_frozen_animation(session):
    """绘制并显示暂停首帧后返回窗口；不启动硬件，也不接管主流程。"""
    import matplotlib.pyplot as plt
    import matplotlib
    if matplotlib.get_backend().lower() == 'agg':
        raise RuntimeError('同步实物需要交互绘图后端；无窗口验证请使用 --demo --headless')
    gui = SynchronizedView(session)
    # Flush the frozen initial image before any serial connection or homing.
    gui.figure.canvas.draw()
    plt.show(block=False)
    gui.figure.canvas.flush_events()
    return gui


def show_synchronized(session):
    """兼容原窗口调用；正式入口在 main 中显式安排绘制、启动及等待。"""
    import matplotlib.pyplot as plt
    gui = open_frozen_animation(session)
    try:
        if not gui.closed:
            session.launch()
            gui.timer.start()
            plt.show(block=True)
    finally:
        gui.close()
        plt.close(gui.figure)
    return gui
