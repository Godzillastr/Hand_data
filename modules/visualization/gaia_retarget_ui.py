"""Manual marker assignment and local, offline Gaia mesh playback."""
import json
from pathlib import Path
import time

import numpy as np

from modules.retargeting.sparse_gaia import FINGERS, points_for_mapping, validate_mapping
from modules.retargeting.sparse_offline import calibrate, file_sha256

COLORS = ['#dc6c39', '#2c8ba9', '#73963b', '#ad6dba', '#c6a331']
REFERENCE_IDS = {100038, 100039, 100040}


def marker_choices(frame, back_ids):
    """Use the same current-frame hand IDs for plot and selection controls."""
    visible = sorted(set(frame) - REFERENCE_IDS)
    return visible, sorted(set(visible) - set(back_ids))


def _limits(ax, points, minimum=.03):
    points = np.asarray(points).reshape(-1, 3)
    center = (points.min(0) + points.max(0)) / 2
    radius = max(float(np.ptp(points, axis=0).max()) * .6, minimum)
    ax.set_xlim(center[0]-radius, center[0]+radius)
    ax.set_ylim(center[1]-radius, center[1]+radius)
    ax.set_zlim(center[2]-radius, center[2]+radius)
    ax.set_box_aspect((1, 1, 1))


def setup_mapping(recording, model, destination):
    """Return a validated, session-bound profile only after explicit Save."""
    import tkinter as tk
    from tkinter import ttk, messagebox
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk

    root = tk.Tk()
    root.title('左手指尖映射与张手标定（离线）')
    root.geometry('1120x760')
    panel = ttk.Frame(root, padding=12); panel.pack(side='right', fill='y')
    plot = ttk.Frame(root); plot.pack(side='left', fill='both', expand=True)
    figure = Figure(figsize=(7.6, 6.5))
    ax = figure.add_subplot(111, projection='3d')
    canvas = FigureCanvasTkAgg(figure, master=plot)
    canvas.get_tk_widget().pack(fill='both', expand=True)
    toolbar = NavigationToolbar2Tk(canvas, plot); toolbar.update()
    ids, _ = marker_choices(recording['frames'][0], [])
    back_default = [20100, 20101, 20102] if {20100, 20101, 20102} <= set(ids) else ['', '', '']
    backs = [tk.StringVar(value=str(i)) for i in back_default]
    finger_vars = {f: tk.StringVar(value='') for f in FINGERS}
    unit = tk.StringVar(value='')
    frame_var = tk.IntVar(value=0)
    status = tk.StringVar(value='请先确认单位、五指对应关系，再选择张手帧。')
    ttk.Label(panel, text='左手；仅处理已有记录\n拖动三维图可旋转视角。', justify='left').pack(anchor='w', pady=(0, 10))
    ttk.Label(panel, text='三个手背刚体点').pack(anchor='w')
    back_boxes = []
    for var in backs:
        box = ttk.Combobox(panel, textvariable=var, values=ids, state='readonly', width=22)
        box.pack(pady=2)
        back_boxes.append(box)
    ttk.Label(panel, text='五指指尖 ID（排除手背与参考点）').pack(anchor='w', pady=(12, 0))
    finger_boxes = {}
    for finger, label in zip(FINGERS, ('拇指', '食指', '中指', '无名指', '小指')):
        ttk.Label(panel, text=label).pack(anchor='w')
        box = ttk.Combobox(panel, textvariable=finger_vars[finger], values=['']+ids,
                           state='readonly', width=22)
        box.pack(pady=2)
        finger_boxes[finger] = box
    ttk.Label(panel, text='原始动捕坐标单位').pack(anchor='w', pady=(12, 0))
    ttk.Combobox(panel, textvariable=unit, values=['mm', 'cm', 'm'],
                 state='readonly', width=22).pack(pady=2)
    ttk.Label(panel, text='选择手指张开、自然伸直的帧\n应与 Gaia 张手姿态大致对应。').pack(anchor='w', pady=(12, 0))
    ttk.Scale(panel, from_=0, to=len(recording['frames'])-1, variable=frame_var,
              orient='horizontal').pack(fill='x', pady=6)
    ttk.Label(panel, textvariable=status, wraplength=250, justify='left').pack(anchor='w', pady=8)
    result = {}

    def profile():
        try:
            mapping = dict(hand='left', back_ids=[int(v.get()) for v in backs],
                           fingers={f: int(v.get()) for f, v in finger_vars.items()},
                           unit=unit.get(), calibration_frame=int(frame_var.get()),
                           session_source_sha256=file_sha256(recording['source']))
            validate_mapping(mapping)
            points_for_mapping(recording['frames'][mapping['calibration_frame']], mapping)
            return mapping
        except (ValueError, KeyError) as exc:
            raise ValueError('请选全八个互不重复的点、单位和有效标定帧。\n'+str(exc)) from exc

    def draw(*_):
        idx = min(max(int(frame_var.get()), 0), len(recording['frames'])-1)
        frame = recording['frames'][idx]
        elev, azim = ax.elev, ax.azim
        ax.clear(); ax.view_init(elev=elev, azim=azim)
        # The three static calibration markers are not part of the hand.
        selected_back_ids = [int(v.get()) for v in backs if v.get()]
        visible, finger_ids = marker_choices(frame, selected_back_ids)
        for box in back_boxes:
            box.configure(values=visible)
        for box in finger_boxes.values():
            box.configure(values=[''] + finger_ids)
        if visible:
            points = np.array([frame[i] for i in visible])
            ax.scatter(*points.T, s=15, color='#b3bac4', depthshade=False)
            for marker_id, point in zip(visible, points):
                ax.text(*point, f'  {marker_id}', fontsize=9, color='#253242')
            _limits(ax, points, minimum=1e-3)
        for finger, color in zip(FINGERS, COLORS):
            selected = finger_vars[finger].get()
            if selected and int(selected) in frame:
                point = frame[int(selected)]
                ax.scatter(*point, s=48, color=color, depthshade=False)
        selected_back = [int(v.get()) for v in backs if v.get() and int(v.get()) in frame]
        if len(selected_back) == 3:
            points = np.array([frame[i] for i in selected_back+[selected_back[0]]])
            ax.plot(*points.T, color='#657080', linewidth=1)
        ax.set_title(f'Left hand — frame {idx} / {len(recording["frames"])-1}, {recording["times"][idx]:.2f} s')
        ax.set_xlabel('X (recording units)'); ax.set_ylabel('Y'); ax.set_zlabel('Z')
        try:
            _, cal = calibrate(recording, profile(), model)
            status.set(f'帧 {idx}；{recording["times"][idx]:.2f} s\n'
                       f'张手标定 RMS：{cal["rms_m"]*1000:.1f} mm\n尺度：{cal["scale"]:.3f}\n'
                       '误差大时请重新检查指尖映射与标定姿态。')
        except ValueError:
            status.set(f'帧 {idx}；{recording["times"][idx]:.2f} s\n请选择五指 ID、坐标单位及张手帧。')
        canvas.draw_idle()

    def save():
        try:
            mapping = profile()
            _, cal = calibrate(recording, mapping, model)
            if cal['rms_m'] > .025:
                raise ValueError(f'张手标定误差 {cal["rms_m"]*1000:.1f} mm 过大；请检查映射、单位和张手帧。')
            path = Path(destination); path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(mapping, indent=2, ensure_ascii=False), encoding='utf-8')
            result.update(mapping)
            root.destroy()
        except ValueError as exc:
            messagebox.showerror('尚不能标定', str(exc), parent=root)

    ttk.Button(panel, text='保存映射并生成离线轨迹', command=save).pack(fill='x', pady=12)
    for var in [*backs, *finger_vars.values(), unit, frame_var]:
        var.trace_add('write', draw)
    draw()
    root.mainloop()
    return result or None


class TrajectoryView:
    """URDF mesh playback in a fixed wrist frame; never drives hardware."""
    def __init__(self, model, trajectory):
        import matplotlib.pyplot as plt
        from matplotlib.widgets import Button, Slider
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection

        self.model, self.data = model, trajectory
        self.figure = plt.figure(figsize=(10, 8))
        self.figure.canvas.manager.set_window_title('Gaia left — offline retargeting')
        self.ax = self.figure.add_subplot(111, projection='3d')
        self.figure.subplots_adjust(bottom=.2, top=.9)
        self.meshes = []
        for name, triangles in model.visuals:
            collection = Poly3DCollection([], facecolor='#8298b2', edgecolor='none', alpha=.95)
            self.ax.add_collection3d(collection)
            self.meshes.append((name, triangles, collection))
        self.target_layer = self.ax.scatter(*np.zeros((3, 5)), s=20, c=COLORS, depthshade=False)
        self.robot_layer = self.ax.scatter([], [], [], s=12, color='#222222', depthshade=False)
        self.status = self.figure.text(.08, .925, '', fontsize=10)
        neutral_tips, _, transforms = model.fk(model.neutral)
        points = [t[:3, 3] for t in transforms.values()] + list(neutral_tips)
        _limits(self.ax, points)
        self.ax.set_xlabel('Gaia X (m)'); self.ax.set_ylabel('Y (m)'); self.ax.set_zlabel('Z (m)')
        self.ax.view_init(elev=20, azim=-55)
        self.ax.set_title('Gaia left / colored targets / black robot tips')
        self.playing, self.index = False, 0
        self.playhead, self.last_tick = float(trajectory['times'][0]), time.monotonic()
        self.slider = Slider(self.figure.add_axes([.17, .105, .69, .035]), 'Time (s)',
                             0, max(float(trajectory['times'][-1]), .001), valinit=0)
        self.slider.on_changed(self.seek)
        self.button = Button(self.figure.add_axes([.17, .035, .15, .05]), 'Play / Pause')
        self.button.on_clicked(self.toggle)
        self.speed = Slider(self.figure.add_axes([.50, .045, .36, .025]), 'Speed', .1, 2., valinit=1.)
        self.timer = self.figure.canvas.new_timer(interval=50)
        self.timer.add_callback(self.tick)
        self.figure.canvas.mpl_connect('close_event', lambda _: self.timer.stop())
        self.update(0)
        self.timer.start()

    def update(self, index):
        self.index = index
        valid_indices = np.flatnonzero(self.data['valid'][:index+1])
        pose_index = valid_indices[-1] if len(valid_indices) else None
        q = self.data['controls'][pose_index] if pose_index is not None else self.model.neutral
        tips, _, transforms = self.model.fk(q)
        for name, triangles, collection in self.meshes:
            transform = transforms[name]
            collection.set_verts(triangles @ transform[:3, :3].T + transform[:3, 3])
        targets = self.data['targets'][index]
        self.target_layer._offsets3d = tuple(targets.T)
        self.robot_layer._offsets3d = tuple(tips.T)
        valid = bool(self.data['valid'][index])
        error = self.data['tip_error_m'][index]*1000
        text = (f'{self.data["times"][index]:.2f} s  |  mean tip error {error:.1f} mm'
                if valid else f'INVALID frame — holding last pose: {self.data["statuses"][index]}')
        self.status.set_text(text); self.status.set_color('#333333' if valid else '#c24435')
        self.figure.canvas.draw_idle()

    def seek(self, value):
        self.playhead = float(value)
        index = np.searchsorted(self.data['times'], value, side='right')-1
        self.update(max(0, min(int(index), len(self.data['times'])-1)))
        self.last_tick = time.monotonic()

    def toggle(self, _event=None):
        if self.playhead >= self.data['times'][-1]:
            self.slider.set_val(0)
        self.playing = not self.playing
        self.last_tick = time.monotonic()

    def tick(self):
        now = time.monotonic()
        elapsed, self.last_tick = now-self.last_tick, now
        if self.playing:
            self.playhead = min(self.playhead+elapsed*self.speed.val, float(self.data['times'][-1]))
            self.slider.set_val(self.playhead)
            if self.playhead >= self.data['times'][-1]:
                self.playing = False


def show_trajectory(model, trajectory, preview=None):
    import matplotlib.pyplot as plt
    view = TrajectoryView(model, trajectory)
    if preview:
        Path(preview).parent.mkdir(parents=True, exist_ok=True)
        view.figure.savefig(preview, dpi=130)
        plt.close(view.figure)
    else:
        plt.show()
    return view
