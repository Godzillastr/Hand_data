"""Shared-clock 2×4 FZMotion skeleton and seven Gaia mesh comparisons."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

import numpy as np

os.environ.setdefault('MPLCONFIGDIR', '/tmp/hand-data-matplotlib')
COLORS = ['#dc6c39', '#2c8ba9', '#73963b', '#ad6dba', '#c6a331']


class ComparisonView:
    def __init__(self, output, interactive=True):
        import mujoco
        import matplotlib.pyplot as plt
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
        from scipy.spatial import ConvexHull
        from modules.retargeting.fzmotion_comparison import validate_methods, LABELS, FINGERS
        from modules.retargeting.fzmotion_hand import sha256
        output = Path(output).expanduser().resolve()
        self.interactive = bool(interactive)
        self.manifest = json.loads((output / 'manifest.json').read_text())
        if self.manifest.get('state') != 'complete':
            raise ValueError('七种方法尚未全部完成，不能生成完整比较图')
        self.method_names = validate_methods(self.manifest['methods'])
        model_path = output / 'model/right_hand.xml'
        if sha256(model_path) != self.manifest['model_sha256']:
            raise ValueError('保存的比较模型与 manifest 哈希不一致')
        with np.load(output / 'input.npz', allow_pickle=False) as z:
            self.source = {key: z[key] for key in z.files}
        self.results = []
        for method in self.method_names:
            with np.load(output / method / 'trajectory.npz', allow_pickle=False) as z:
                result = {key: z[key] for key in z.files}
            if not np.array_equal(result['times'], self.source['times']):
                raise ValueError(f'{method} 的时间轴不一致')
            self.results.append(result)
        self.model = mujoco.MjModel.from_xml_path(str(model_path))
        self.native = mujoco.MjData(self.model)
        self.tip_sites = [self.model.site(f'right_{finger}_tip').id for finger in FINGERS]
        self.figure = plt.figure(figsize=(20, 11.2), facecolor='#f5f7fa')
        if self.interactive and getattr(self.figure.canvas, 'manager', None) is not None:
            self.figure.canvas.manager.set_window_title('FZMotion / seven retargeters / Gaia right')
        self.axes = np.array([self.figure.add_subplot(2, 4, i + 1, projection='3d') for i in range(8)]).reshape(2, 4)
        bottom_margin = .16 if self.interactive else .08
        self.figure.subplots_adjust(left=.025, right=.975, top=.88, bottom=bottom_margin, wspace=.08, hspace=.22)
        self.figure.suptitle('FZMotion → Gaia right hand / seven-method comparison', fontsize=19, y=.98)
        self.figure.text(.5, .946,
                         f'Same observations · palm alignment · fixed scale {self.manifest["scale"]:.3f} · mesh tip proxies',
                         ha='center', fontsize=11, color='#52616d')
        self.status = self.figure.text(.5, .913, '', ha='center', fontsize=11, color='#263c50')
        self.axes.flat[0].set_title('FZMotion skeleton', fontsize=13, pad=16)
        self.source_status = self.axes.flat[0].text2D(.5, 1., '', transform=self.axes.flat[0].transAxes,
                                                     ha='center', fontsize=9)
        self.source_lines = []
        for start, color in zip((1, 5, 9, 13, 17), COLORS):
            line, = self.axes.flat[0].plot([], [], [], '-o', color=color, linewidth=2.4, markersize=3)
            self.source_lines.append((np.r_[0, np.arange(start, start + 4)], line))
        self.mesh_geometry = []
        for geom in range(self.model.ngeom):
            if self.model.geom_type[geom] != mujoco.mjtGeom.mjGEOM_MESH:
                continue
            mesh = int(self.model.geom_dataid[geom])
            offset, count = self.model.mesh_vertadr[mesh], self.model.mesh_vertnum[mesh]
            vertices = np.array(self.model.mesh_vert[offset:offset + count])
            self.mesh_geometry.append((geom, vertices[ConvexHull(vertices).simplices]))
        self.meshes, self.targets, self.tips, self.method_status = [], [], [], []
        for ax, method in zip(list(self.axes.flat)[1:], self.method_names):
            ax.set_title(LABELS[method], fontsize=13, pad=16)
            self.method_status.append(ax.text2D(.5, 1., '', transform=ax.transAxes, ha='center', fontsize=9))
            artists = []
            for _, _triangles in self.mesh_geometry:
                artist = Poly3DCollection([], edgecolor='none', alpha=1.)
                ax.add_collection3d(artist)
                artists.append(artist)
            self.meshes.append(artists)
            self.targets.append(ax.scatter(*np.zeros((3, 5)), c=COLORS, s=12, depthshade=False))
            self.tips.append(ax.scatter([], [], [], c='#142b40', s=9, depthshade=False))
        finite = self.source['targets'].reshape(-1, 3)
        finite = finite[np.isfinite(finite).all(axis=1)]
        self.native.qpos[:] = self.manifest['neutral_qpos']
        mujoco.mj_forward(self.model, self.native)
        bounds = [finite, self.native.xpos.copy(), self.native.site_xpos.copy()]
        for result in self.results:
            for i in np.flatnonzero(result['valid']):
                self.native.qpos[:] = result['angles'][i]
                mujoco.mj_forward(self.model, self.native)
                bounds.append(self.native.site_xpos[self.tip_sites].copy())
        points = np.concatenate(bounds)
        low, high = points.min(0), points.max(0)
        center = (low + high) / 2
        radius = max(.11, np.max(high - low) * .62)
        for ax in self.axes.flat:
            ax.set_xlim(center[0] - radius, center[0] + radius)
            ax.set_ylim(center[1] - radius, center[1] + radius)
            ax.set_zlim(center[2] - radius, center[2] + radius)
            ax.set_box_aspect((1, 1, 1))
            ax.set_xlabel('X (m)', fontsize=8, labelpad=-2)
            ax.set_ylabel('Y (m)', fontsize=8, labelpad=-2)
            ax.set_zlabel('Z (m)', fontsize=8, labelpad=-2)
            ax.tick_params(labelsize=6, pad=0)
            ax.view_init(elev=22, azim=-55)
        caption_y = .125 if self.interactive else .035
        self.figure.text(.5, caption_y,
                         'Colors: thumb / index / middle / ring / little. Black: robot tips. INVALID: preceding valid pose held for display.',
                         ha='center', fontsize=10, color='#52616d')
        self.playing, self.playhead, self.index = False, 0., 0
        self.last_tick = time.monotonic()
        self.slider = None
        self.button = None
        self.speed = None
        self.timer = None
        if self.interactive:
            from matplotlib.widgets import Button, Slider
            self.slider = Slider(self.figure.add_axes([.16, .080, .70, .021]), 'Time (s)',
                                 0, max(float(self.source['times'][-1]), .001), valinit=0)
            self.slider.on_changed(self.seek)
            self.button = Button(self.figure.add_axes([.16, .023, .12, .032]), 'Play / Pause')
            self.button.on_clicked(self.toggle)
            self.speed = Slider(self.figure.add_axes([.57, .027, .29, .021]), 'Speed', .1, 2., valinit=1.)
            self.timer = self.figure.canvas.new_timer(interval=80)
            self.timer.add_callback(self.tick)
            self.figure.canvas.mpl_connect('close_event', lambda _: self.timer.stop())
            self.figure.canvas.mpl_connect('key_press_event', self.key)
            self.figure.canvas.mpl_connect('button_release_event', self.sync_camera)
            self.update(0)
            self.timer.start()
        else:
            self.update(0, redraw=False)

    def set_time(self, seconds, redraw=True):
        value = float(np.clip(seconds, 0., float(self.source['times'][-1])))
        if self.slider is not None:
            self.slider.set_val(value)
        else:
            self.playhead = value
            index = np.searchsorted(self.source['times'], value, side='right') - 1
            self.update(max(0, min(int(index), len(self.source['times']) - 1)), redraw=redraw)

    def update(self, index, redraw=True):
        import mujoco
        self.index = int(index)
        points = self.source['targets'][index]
        for indices, line in self.source_lines:
            line.set_data_3d(*points[indices].T)
        observed = bool(self.source['observation_valid'][index])
        self.source_status.set_text('aligned / scaled' if observed else 'INVALID observation')
        self.source_status.set_color('#52616d' if observed else '#b54032')
        self.status.set_text(f'{self.source["times"][index]:.3f} s  |  source frame {self.source["frame_numbers"][index]}  |  all 8 panels synchronized')
        light = np.array([.3, -.5, .8])
        light /= np.linalg.norm(light)
        for k, result in enumerate(self.results):
            history = np.flatnonzero(result['valid'][:index + 1])
            self.native.qpos[:] = result['angles'][history[-1]] if len(history) else self.manifest['neutral_qpos']
            mujoco.mj_forward(self.model, self.native)
            for (geom, triangles), artist in zip(self.mesh_geometry, self.meshes[k]):
                rotation = self.native.geom_xmat[geom].reshape(3, 3)
                world = triangles @ rotation.T + self.native.geom_xpos[geom]
                artist.set_verts(world)
                normals = np.cross(world[:, 1] - world[:, 0], world[:, 2] - world[:, 0])
                normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
                shade = .55 + .45 * np.abs(normals @ light)
                artist.set_facecolor(shade[:, None] * np.array([.55, .68, .80]))
            self.targets[k]._offsets3d = tuple(points[[4, 8, 12, 16, 20]].T)
            self.tips[k]._offsets3d = tuple(self.native.site_xpos[self.tip_sites].T)
            if result['valid'][index]:
                error = np.mean(result['tip_error_m'][index]) * 1000
                direction = np.mean(result['direction_error_deg'][index])
                self.method_status[k].set_text(f'tip {error:.1f} mm  |  distal {direction:.1f}°')
                self.method_status[k].set_color('#52616d')
            else:
                self.method_status[k].set_text('INVALID / previous pose shown')
                self.method_status[k].set_color('#b54032')
        if redraw:
            self.figure.canvas.draw_idle()

    def render_mp4(self, mp4_path, fps=None, dpi=100):
        mp4_path = Path(mp4_path).expanduser().resolve()
        mp4_path.parent.mkdir(parents=True, exist_ok=True)
        fps = float(fps or self.manifest.get('sample_fps', 20.))
        total = len(self.source['times'])
        self.figure.set_dpi(dpi)
        self.figure.canvas.draw()
        width, height = self.figure.canvas.get_width_height()
        ffmpeg_bin = shutil.which('ffmpeg')
        if ffmpeg_bin:
            cmd = [
                ffmpeg_bin, '-y',
                '-f', 'rawvideo',
                '-vcodec', 'rawvideo',
                '-s', f'{width}x{height}',
                '-pix_fmt', 'rgba',
                '-r', str(fps),
                '-i', '-',
                '-an',
                '-vcodec', 'libx264',
                '-pix_fmt', 'yuv420p',
                '-crf', '20',
                '-preset', 'fast',
                '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2',
                str(mp4_path)
            ]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                for idx in range(total):
                    self.update(idx, redraw=False)
                    self.figure.canvas.draw()
                    proc.stdin.write(self.figure.canvas.buffer_rgba().tobytes())
                    if (idx + 1) % 10 == 0 or idx + 1 == total:
                        print(f'[MP4 离线渲染] {idx + 1}/{total} 帧', flush=True)
                proc.stdin.close()
                stderr_out = proc.stderr.read().decode('utf-8', errors='replace')
                proc.wait()
                if proc.returncode != 0:
                    raise RuntimeError(f'FFmpeg 编码失败: {stderr_out}')
            finally:
                if proc.stdin and not proc.stdin.closed:
                    proc.stdin.close()
                if proc.stderr:
                    proc.stderr.close()
        else:
            from matplotlib.animation import FFMpegWriter
            writer = FFMpegWriter(fps=fps, bitrate=2400)
            with writer.saving(self.figure, str(mp4_path), dpi=dpi):
                for idx in range(total):
                    self.update(idx, redraw=False)
                    writer.grab_frame()
                    if (idx + 1) % 10 == 0 or idx + 1 == total:
                        print(f'[MP4 离线渲染] {idx + 1}/{total} 帧', flush=True)

    def seek(self, value):
        self.playhead = float(value)
        index = np.searchsorted(self.source['times'], value, side='right') - 1
        self.update(max(0, min(int(index), len(self.source['times']) - 1)))
        self.last_tick = time.monotonic()

    def toggle(self, _event=None):
        if self.playhead >= self.source['times'][-1]:
            self.slider.set_val(0)
        self.playing = not self.playing
        self.last_tick = time.monotonic()

    def tick(self):
        now = time.monotonic()
        elapsed, self.last_tick = now - self.last_tick, now
        if self.playing:
            value = min(self.playhead + elapsed * self.speed.val, float(self.source['times'][-1]))
            self.slider.set_val(value)
            if value >= self.source['times'][-1]:
                self.playing = False

    def key(self, event):
        if event.key == ' ':
            self.toggle()
        elif event.key in ('left', 'right'):
            self.playing = False
            index = np.clip(self.index + (-1 if event.key == 'left' else 1), 0, len(self.source['times']) - 1)
            self.slider.set_val(self.source['times'][index])

    def sync_camera(self, event):
        if event.inaxes not in self.axes.flat:
            return
        source = event.inaxes
        for ax in self.axes.flat:
            ax.view_init(elev=source.elev, azim=source.azim)
            ax.set_xlim(source.get_xlim())
            ax.set_ylim(source.get_ylim())
            ax.set_zlim(source.get_zlim())
        self.figure.canvas.draw_idle()


def show_comparison(output, preview=None, at=0., *, snapshot_times=None, interactive=False, mp4=None, dpi=100):
    if not np.isfinite(at) or at < 0:
        raise ValueError('查看时间必须是有限非负秒数')
    output = Path(output).expanduser().resolve()
    snapshot_times = list(snapshot_times or [])
    if any(not np.isfinite(t) or t < 0 for t in snapshot_times):
        raise ValueError('截图时间必须是有限非负秒数')
    if (preview or mp4) and not interactive:
        import matplotlib
        matplotlib.use('Agg')
    if preview:
        preview = Path(preview).expanduser().resolve()
        manifest = json.loads((output / 'manifest.json').read_text())
        if preview.is_relative_to(Path(manifest['session']).resolve()) or preview.suffix.lower() != '.png':
            raise ValueError('预览必须是原始会话之外的 PNG')
    import matplotlib.pyplot as plt
    viewer = ComparisonView(output, interactive=interactive)
    viewer.set_time(min(at, float(viewer.source['times'][-1])), redraw=interactive)
    if preview:
        preview.parent.mkdir(parents=True, exist_ok=True)
        viewer.figure.savefig(preview, dpi=150, facecolor=viewer.figure.get_facecolor())
        for i, seconds in enumerate(snapshot_times):
            viewer.set_time(min(seconds, float(viewer.source['times'][-1])), redraw=False)
            viewer.figure.savefig(output / f'comparison_{i:02d}_{seconds:.3f}s.png',
                                  dpi=150, facecolor=viewer.figure.get_facecolor())
        viewer.set_time(min(at, float(viewer.source['times'][-1])), redraw=interactive)
    if mp4 is not None:
        viewer.render_mp4(mp4, fps=viewer.manifest.get('sample_fps', 20.), dpi=dpi)
        viewer.set_time(min(at, float(viewer.source['times'][-1])), redraw=interactive)
    if interactive or (not preview and mp4 is None):
        plt.show()
    else:
        if viewer.timer is not None:
            viewer.timer.stop()
        plt.close(viewer.figure)
    return viewer