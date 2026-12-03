"""Timestamp-driven FZMotion/Gaia AKO playback, with no device connections."""
import json
import os
from pathlib import Path
import time

import numpy as np

os.environ.setdefault('MPLCONFIGDIR', '/tmp/hand-data-matplotlib')

COLORS = ['#dc6c39', '#2c8ba9', '#73963b', '#ad6dba', '#c6a331']


def _display_vertices(vertices, budget):
    """Bound visualization cost; retain axis extrema, never alter model/FK data."""
    if budget is None or len(vertices) <= budget:
        return vertices
    if not isinstance(budget, int) or budget < 8:
        raise ValueError('显示网格顶点预算必须是至少 8 的整数')
    indices = list(dict.fromkeys([*np.argmin(vertices, axis=0), *np.argmax(vertices, axis=0)]))
    distances = np.full(len(vertices), np.inf)
    for index in indices:
        distances = np.minimum(distances, np.sum((vertices - vertices[index]) ** 2, axis=1))
    while len(indices) < budget:
        index = int(np.argmax(distances))
        if distances[index] <= 1e-20:
            break
        indices.append(index)
        distances = np.minimum(distances, np.sum((vertices - vertices[index]) ** 2, axis=1))
    return vertices[indices]


class TrajectoryView:
    def __init__(self, output, *, external_control=False, mesh_max_vertices=None):
        import matplotlib.pyplot as plt
        from matplotlib.widgets import Button, Slider
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection
        import mujoco
        from scipy.spatial import ConvexHull

        self.external_control = external_control
        output = Path(output).expanduser().resolve()
        self.manifest = json.loads((output / 'manifest.json').read_text())
        with np.load(output / 'trajectory.npz', allow_pickle=False) as bundle:
            self.data = {key: bundle[key] for key in bundle.files}
        self.model = mujoco.MjModel.from_xml_path(str(output / 'model/right_hand.xml'))
        self.mjdata = mujoco.MjData(self.model)
        self.addresses = np.array([self.model.joint(n).qposadr[0] for n in self.manifest['joint_names']])
        self.tip_sites = [self.model.site(f'right_{finger}_tip').id
                          for finger in ('thumb', 'index', 'middle', 'ring', 'little')]
        self.figure = plt.figure(figsize=(13, 7.8), facecolor='#f6f8fa')
        self.figure.canvas.manager.set_window_title('FZMotion right hand → Gaia / AKO')
        self.left = self.figure.add_subplot(121, projection='3d')
        self.right = self.figure.add_subplot(122, projection='3d')
        self.figure.subplots_adjust(left=.025, right=.975, bottom=.20, top=.84, wspace=.03)
        self.figure.suptitle('FZMotion right hand → Gaia right hand', fontsize=17, y=.98)
        self.figure.text(.5, .925, 'AKO · wrist-relative targets · fingertip orientation · pinch objectives',
                         ha='center', color='#52616d', fontsize=11)
        self.status = self.figure.text(.5, .87, '', ha='center', fontsize=10)
        self.left.set_title('FZMotion skeleton / aligned and scaled', fontsize=11)
        self.right.set_title('Gaia / colored targets + black robot tips', fontsize=11)
        self.source_lines = []
        for start, color in zip((1, 5, 9, 13, 17), COLORS):
            line, = self.left.plot([], [], [], '-o', color=color, linewidth=2.4, markersize=4)
            self.source_lines.append((np.r_[0, np.arange(start, start + 4)], line))
        self.target_layer = self.right.scatter(*np.zeros((3, 5)), c=COLORS, s=34, depthshade=False)
        self.robot_layer = self.right.scatter([], [], [], c='#152737', s=18, depthshade=False)
        self.meshes = []
        for geom in range(self.model.ngeom):
            if self.model.geom_type[geom] != mujoco.mjtGeom.mjGEOM_MESH:
                continue
            mesh = self.model.geom_dataid[geom]
            offset, count = self.model.mesh_vertadr[mesh], self.model.mesh_vertnum[mesh]
            vertices = np.asarray(self.model.mesh_vert[offset:offset + count], dtype=float)
            vertices = _display_vertices(vertices, mesh_max_vertices)
            # Closed convex envelopes are visualization-only. FK and solver
            # retain the original model and calibrated mesh tip proxy sites.
            triangles = vertices[ConvexHull(vertices).simplices]
            artist = Poly3DCollection([], edgecolor='none', alpha=1.)
            self.right.add_collection3d(artist)
            self.meshes.append((geom, triangles, artist))
        finite = self.data['targets'].reshape(-1, 3)
        finite = finite[np.isfinite(finite).all(axis=1)]
        if not len(finite):
            finite = np.array([[0., 0., 0.], [.2, .1, .1]])
        low, high = finite.min(0), finite.max(0)
        center = (low + high) / 2
        radius = max(.09, np.max(high - low) * .64)
        for ax in (self.left, self.right):
            ax.set_facecolor('#ffffff')
            ax.set_xlim(center[0] - radius, center[0] + radius)
            ax.set_ylim(center[1] - radius, center[1] + radius)
            ax.set_zlim(center[2] - radius, center[2] + radius)
            ax.set_box_aspect((1, 1, 1))
            ax.set_xlabel('X (m)', fontsize=9)
            ax.set_ylabel('Y (m)', fontsize=9)
            ax.set_zlabel('Z (m)', fontsize=9)
            ax.tick_params(labelsize=8)
            ax.view_init(elev=22, azim=-55)
        self.figure.text(.5, .16,
                         'Thumb / index / middle / ring / little · structural thumb base inferred · mesh tips are geometric proxies',
                         ha='center', fontsize=9, color='#52616d')
        self.slider = Slider(self.figure.add_axes([.15, .10, .72, .025]), 'Time (s)',
                             0, max(float(self.data['times'][-1]), .001), valinit=0)
        self.slider.on_changed(self.seek)
        self.button = Button(self.figure.add_axes([.15, .035, .15, .04]), 'Play / Pause')
        self.button.on_clicked(self.toggle)
        self.speed = Slider(self.figure.add_axes([.53, .04, .34, .025]), 'Speed', .1, 2., valinit=1.)
        self.playing, self.index, self.playhead = False, 0, 0.
        self.last_tick = time.monotonic()
        self.timer = self.figure.canvas.new_timer(interval=40)
        self.timer.add_callback(self.tick)
        self.figure.canvas.mpl_connect('close_event', lambda _: self.timer.stop())
        self.figure.canvas.mpl_connect('key_press_event', self.key)
        self.update(0)
        if external_control:
            self.slider.set_active(False)
            self.speed.set_active(False)
            self.button.set_active(False)
            self.button.label.set_text('Hardware controlled')
        else:
            self.timer.start()

    def update(self, index, *, robot_index=None, redraw=True):
        import mujoco
        self.index = int(index)
        pose_index = index if robot_index is None else robot_index
        history = np.flatnonzero(self.data['valid'][:pose_index + 1])
        limits = np.asarray(self.manifest['joint_limits_rad'])
        q = self.data['angles'][history[-1]] if len(history) else np.clip(np.zeros(20), limits[:, 0], limits[:, 1])
        self.mjdata.qpos[self.addresses] = q
        mujoco.mj_forward(self.model, self.mjdata)
        light = np.array([.3, -.5, .8])
        light /= np.linalg.norm(light)
        for geom, triangles, artist in self.meshes:
            rotation = self.mjdata.geom_xmat[geom].reshape(3, 3)
            world = triangles @ rotation.T + self.mjdata.geom_xpos[geom]
            artist.set_verts(world)
            normals = np.cross(world[:, 1] - world[:, 0], world[:, 2] - world[:, 0])
            normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
            shade = .55 + .45 * np.abs(normals @ light)
            artist.set_facecolor(shade[:, None] * np.array([.55, .68, .80]))
        points = self.data['targets'][index]
        for indices, line in self.source_lines:
            line.set_data_3d(*points[indices].T)
        self.target_layer._offsets3d = tuple(points[[4, 8, 12, 16, 20]].T)
        self.robot_layer._offsets3d = tuple(self.mjdata.site_xpos[self.tip_sites].T)
        prefix = f'{self.data["times"][index]:.3f} s  |  source frame {self.data["frame_numbers"][index]}'
        if self.data['valid'][index]:
            tip = np.mean(self.data['tip_error_m'][index]) * 1000
            angle = np.mean(self.data['direction_error_deg'][index])
            self.status.set_text(f'{prefix}  |  mean tip error {tip:.1f} mm  |  distal direction {angle:.1f}°')
            self.status.set_color('#253a48')
        else:
            self.status.set_text(f'{prefix}  |  INVALID — holding preceding valid pose\n{self.data["statuses"][index]}')
            self.status.set_color('#b54032')
        if redraw:
            self.figure.canvas.draw_idle()

    def seek(self, value):
        if self.external_control:
            return
        self.playhead = float(value)
        index = np.searchsorted(self.data['times'], value, side='right') - 1
        self.update(max(0, min(int(index), len(self.data['times']) - 1)))
        self.last_tick = time.monotonic()

    def toggle(self, _event=None):
        if self.external_control:
            return
        if self.playhead >= self.data['times'][-1]:
            self.slider.set_val(0)
        self.playing = not self.playing
        self.last_tick = time.monotonic()

    def key(self, event):
        if self.external_control:
            return
        if event.key == ' ':
            self.toggle()
        elif event.key in ('left', 'right'):
            self.playing = False
            index = np.clip(self.index + (-1 if event.key == 'left' else 1), 0, len(self.data['times']) - 1)
            self.slider.set_val(self.data['times'][index])

    def tick(self):
        if self.external_control:
            return
        now = time.monotonic()
        elapsed, self.last_tick = now - self.last_tick, now
        if self.playing:
            value = min(self.playhead + elapsed * self.speed.val, float(self.data['times'][-1]))
            self.slider.set_val(value)
            if value >= self.data['times'][-1]:
                self.playing = False


def show_trajectory(output, preview=None):
    if preview:
        import matplotlib
        matplotlib.use('Agg')
        output = Path(output).expanduser().resolve()
        manifest = json.loads((output / 'manifest.json').read_text())
        preview = Path(preview).expanduser().resolve()
        if preview.is_relative_to(Path(manifest['session']).resolve()):
            raise ValueError('预览不能写入原始会话目录')
        if preview.suffix.lower() != '.png':
            raise ValueError('预览必须保存为 PNG')
    import matplotlib.pyplot as plt
    viewer = TrajectoryView(output)
    if preview:
        preview.parent.mkdir(parents=True, exist_ok=True)
        viewer.figure.savefig(preview, dpi=140, facecolor=viewer.figure.get_facecolor())
        viewer.timer.stop()
        plt.close(viewer.figure)
    else:
        plt.show()
    return viewer
