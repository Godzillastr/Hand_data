import os
from pathlib import Path
import sys


def _find_sdk_dir():
    """自适应查找 SDK 目录"""
    env_path = os.environ.get("HDX_TACTILE_SDK_PATH", "")
    if env_path:
        p = Path(env_path).resolve()
        if (p / "glove_api").exists():
            return p
    script_dir = Path(__file__).resolve().parent
    for parent in [script_dir.parent, *script_dir.parents]:
        candidate = parent / "sdk"
        if (candidate / "glove_api").exists():
            return candidate
    try:
        import glove_api  # noqa: F401
        return None
    except ImportError:
        pass
    return None


_sdk_dir = _find_sdk_dir()
if _sdk_dir and str(_sdk_dir) not in sys.path:
    sys.path.insert(0, str(_sdk_dir))

import numpy as np
from PyQt5.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout
from PyQt5.QtCore import QTimer
from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from matplotlib.colors import Normalize
from scipy.ndimage import zoom
import time
import re
import math
import matplotlib.pyplot as plt
import trimesh
import pyvista as pv
from pyvistaqt import QtInteractor
from src.data_receive import StableBLEReceiver
from config.config_loader import Tactile_Config


plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'SimHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False


import matplotlib.pyplot as plt

plt.rcParams['font.sans-serif'] = ['Arial Unicode MS', 'SimHei', 'DejaVu Sans']
plt.rcParams['axes.unicode_minus'] = False


class TactileSensorVisualizer(QMainWindow):
    def __init__(self,
                 timeout=None,
                 num_sensors=None,
                 sensor_shape=None,
                 hand_model=None,
                 mesh_reduction_factor=None,
                 address=None,
                 uuid=None,
                 ble_name=None):

        super().__init__()

        self.timeout = timeout if timeout is not None else Tactile_Config.visualization.timeout
        self.num_sensors = num_sensors if num_sensors is not None else Tactile_Config.sensor.num_sensors
        self.sensor_shape = sensor_shape if sensor_shape is not None else Tactile_Config.sensor.sensor_shape
        self.hand_model = hand_model if hand_model is not None else Tactile_Config.visualization.hand_model
        self.mesh_reduction_factor = mesh_reduction_factor if mesh_reduction_factor is not None else Tactile_Config.visualization.mesh_reduction_factor

        self.calibration_data = None

        self.display_shape = Tactile_Config.sensor.display_shape
        self.zoom_factor = self.display_shape[0] / self.sensor_shape[0]
        self.data_length = self.num_sensors * self.sensor_shape[0] * self.sensor_shape[1]

        self.MIN_PRESSURE_THRESHOLD = Tactile_Config.sensor.min_pressure_threshold
        self.MAX_PRESSURE_FOR_SCALING = Tactile_Config.sensor.max_pressure_for_scaling
        self.MIN_ARROW_LENGTH = Tactile_Config.sensor.min_arrow_length
        self.MAX_ARROW_LENGTH = Tactile_Config.sensor.max_arrow_length
        self.log_scale_a, self.log_scale_b = self._precompute_log_scale()

        self.fingertips = {
            'thumb': np.array([-5, -27, -7]), 'index': np.array([-35, -15, -2.5]),
            'middle': np.array([-40, -7, -3]), 'ring': np.array([-37, 2, -3]),
            'pinky': np.array([-30, 10, -5])
        }
        
        # 每个手指的球面半径（可以分开调整）
        self.finger_radius = {
            'thumb': 5.0,    # 拇指半径
            'index': 4.0,    # 食指半径
            'middle': 4.0,   # 中指半径
            'ring': 3.5,     # 无名指半径
            'pinky': 3.5     # 小指半径
        }
        
        # 每个手指的球心偏移（相对于指尖位置）
        self.finger_offset = {
            'thumb': np.array([0, 0.5, 1.5]),        # 拇指偏移
            'index': np.array([0.7, -0.4, 3.5]),     # 食指偏移
            'middle': np.array([1.6, 1, 2]),         # 中指偏移
            'ring': np.array([1.6, 0, 2]),           # 无名指偏移
            'pinky': np.array([0, -0.4, 2])          # 小指偏移
        }
        
        # 每个手指的角度范围（phi角度范围）
        self.finger_angle_range = {
            'thumb': (np.pi*2/3*1.05, np.pi),      # 拇指角度范围
            'index': (np.pi*2/3*1.05, np.pi),      # 食指角度范围  
            'middle': (np.pi*2/3*1.05, np.pi),     # 中指角度范围
            'ring': (np.pi*2/3, np.pi),       # 无名指角度范围
            'pinky': (np.pi*2/3, np.pi)       # 小指角度范围
        }
        
        self.setWindowTitle("Tactile Sensor Visualization")
        self.setup_ui()

        self.address = address
        self.uuid = uuid if uuid is not None else Tactile_Config.ble.notify_uuid
        self.device_name = ble_name if ble_name is not None else Tactile_Config.ble.name
        self.ble = StableBLEReceiver(
            uuid=self.uuid,
            address=self.address,
            device_name=self.device_name,
        )

    def _precompute_log_scale(self):
        if self.MAX_PRESSURE_FOR_SCALING > self.MIN_PRESSURE_THRESHOLD:
            a = (self.MAX_ARROW_LENGTH - self.MIN_ARROW_LENGTH) / \
                math.log(self.MAX_PRESSURE_FOR_SCALING / self.MIN_PRESSURE_THRESHOLD)
            b = self.MIN_ARROW_LENGTH - a * math.log(self.MIN_PRESSURE_THRESHOLD)
            return a, b
        return 0, self.MIN_ARROW_LENGTH

    def setup_ui(self):
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        layout = QHBoxLayout(main_widget)

        # 左侧面板: 热力图
        heatmap_container = QWidget()
        heatmap_layout = QVBoxLayout(heatmap_container)
        self.heatmap_canvases = []
        self.heatmap_axes = []
        self.heatmap_images = []
        self.heatmap_titles = []

        for i in range(self.num_sensors):
            fig = Figure(figsize=(2, 2))
            canvas = FigureCanvas(fig)
            ax = fig.add_subplot(111)
            img = ax.imshow(np.zeros(self.display_shape), cmap='hot', norm=Normalize(vmin=0, vmax=100), interpolation='bicubic')
            title = ax.set_title(f'Sensor {i+1} (Interpolated)')
            ax.set_xticks([]); ax.set_yticks([])
            fig.tight_layout()
            
            self.heatmap_canvases.append(canvas)
            self.heatmap_axes.append(ax)
            self.heatmap_images.append(img)
            self.heatmap_titles.append(title)
            heatmap_layout.addWidget(canvas)
        
        # 右侧面板: 3D 可视化
        plotter_container = QWidget()
        plotter_layout = QVBoxLayout(plotter_container)
        self.plotter = QtInteractor(self)
        plotter_layout.addWidget(self.plotter.interactor)

        layout.addWidget(heatmap_container, 1) # 1/4 宽度
        layout.addWidget(plotter_container, 3) # 3/4 宽度

        self.setup_3d_scene()

    def setup_3d_scene(self):
        self.hand_mesh = self.load_and_simplify_obj(self.mesh_reduction_factor)
        self.plotter.add_mesh(self.hand_mesh, name='hand', style='surface', color='lightblue', opacity=0.4)

        self.arrows = {}
        self.sensor_planes = {}
        colors = ['red', 'green', 'blue', 'cyan', 'magenta']
        
        for i, (name, pos) in enumerate(self.fingertips.items()):
            # 创建力向量箭头
            arrow = pv.Arrow(start=pos, direction=[0, 0, 1], scale=0.1)
            actor = self.plotter.add_mesh(arrow, color=colors[i], lighting=False)
            actor.visibility = False
            self.arrows[name] = actor
            
            # 创建传感器曲面 - 整个半球面，按九宫格方式分配数据
            sphere_radius = self.finger_radius[name]  # 使用每个手指对应的半径
            sphere_center = pos + self.finger_offset[name]  # 使用每个手指对应的偏移
            phi_start, phi_end = self.finger_angle_range[name]  # 使用每个手指对应的角度范围
            
            # 创建整个半球面网格
            resolution = 20  # 足够的分辨率
            angles_theta = np.linspace(0, 2*np.pi, resolution)
            angles_phi = np.linspace(phi_start, phi_end, resolution)
            theta_grid, phi_grid = np.meshgrid(angles_theta, angles_phi)
            
            # 球面坐标转换为笛卡尔坐标
            x = sphere_radius * np.sin(phi_grid) * np.cos(theta_grid) + sphere_center[0]
            y = sphere_radius * np.sin(phi_grid) * np.sin(theta_grid) + sphere_center[1]
            z = sphere_radius * np.cos(phi_grid) + sphere_center[2]
            
            points = np.column_stack([x.flatten(), y.flatten(), z.flatten()])
            
            # 创建三角形网格
            faces = []
            for row in range(resolution-1):
                for col in range(resolution-1):
                    # 当前四边形的四个顶点
                    p1 = row * resolution + col
                    p2 = row * resolution + ((col + 1) % resolution)  # 处理周期性边界
                    p3 = (row + 1) * resolution + ((col + 1) % resolution)
                    p4 = (row + 1) * resolution + col
                    
                    # 创建两个三角形
                    faces.extend([3, p1, p2, p3])
                    faces.extend([3, p1, p3, p4])
            
            # 创建整个半球面
            fingertip_surface = pv.PolyData(points, faces)
            
            # 为每个顶点分配数据 - 使用九宫格投影方式
            sensor_values = np.zeros(fingertip_surface.n_points)
            
            # 对每个顶点，将其投影到一个平面上，然后判断属于哪个3x3格子
            for point_idx, point in enumerate(points):
                # 将3D点投影到2D平面 (使用x, y坐标)
                relative_point = point - sphere_center
                proj_x = relative_point[0]
                proj_y = relative_point[1]
                
                # 标准化到[-1, 1]范围
                max_radius = sphere_radius * 0.8  # 稍微收缩边界
                norm_x = np.clip(proj_x / max_radius, -1, 1)
                norm_y = np.clip(proj_y / max_radius, -1, 1)
                
                # 映射到3x3网格 [0, 1, 2]
                grid_col = int((norm_x + 1) / 2 * 3)
                grid_row = int((norm_y + 1) / 2 * 3)
                
                # 确保在有效范围内
                grid_col = np.clip(grid_col, 0, 2)
                grid_row = np.clip(grid_row, 0, 2)
                
                # 分配传感器值（先用随机值，稍后会更新）- 逆时针旋转90度
                # 逆时针旋转90度变换: [row, col] -> [col, 2-row]
                rotated_row = grid_col
                rotated_col = 2 - grid_row
                # 使用旋转后的位置来生成初始值
                sensor_values[point_idx] = 20 + np.random.rand() * 30
            
            fingertip_surface['sensor_data'] = sensor_values
            
            # 添加到绘图器 - 使用flat shading让边界更分明
            surface_actor = self.plotter.add_mesh(fingertip_surface, 
                                                name=f'sensor_surface_{i}', 
                                                scalars='sensor_data', cmap='hot', 
                                                show_scalar_bar=False, opacity=0.9,
                                                clim=[0, 100],
                                                interpolate_before_map=False,  # 禁用插值
                                                style='surface',
                                                smooth_shading=False)  # 使用flat shading
            
            print(f"Created sensor surface for fingertip {name}:")
            print(f"  - Radius: {sphere_radius}")
            print(f"  - Offset: {self.finger_offset[name]}")  
            print(f"  - Angle range: {phi_start:.2f} to {phi_end:.2f} ({phi_start*180/np.pi:.1f}° to {phi_end*180/np.pi:.1f}°)")
            print(f"  - Points: {fingertip_surface.n_points}")
            
            # 存储曲面信息
            self.sensor_planes[name] = {'mesh': fingertip_surface, 'actor': surface_actor}
        
        self.plotter.view_isometric()
        self.plotter.camera.elevation = 45
        self.plotter.camera.azimuth = 45
        # API变更：enable_zoom_scaling 在当前版本中不再可用，而且默认行为可能已包含此功能
        # self.plotter.enable_zoom_scaling()

        # 设置初始视角
        self.plotter.camera_position = 'xy'

    
    def calibrate(self):
        print("开始校准...")
        sum_array = np.zeros((self.num_sensors, *self.sensor_shape))
        start_time, count = time.time(), 0
        while time.time() - start_time < 15: # 缩短校准时间
            if (data := self._read_raw_data()) is not None:
                sum_array += data
                count += 1
                time.sleep(0.02)                              # 20ms 读一次
        if count > 0:
            self.calibration_data = sum_array / count
            print(f"校准完成, 使用了 {count} 个样本。")
            return True
        print("校准失败。")
        return False

    def load_and_simplify_obj(self, reduction_factor):
        try:
            mesh = trimesh.load(self.hand_model, force='mesh')
            original_faces = len(mesh.faces)
            print(f"原始网格: {original_faces} 个面")
            
            if not (0 < reduction_factor < 1):
                return pv.wrap(mesh)

            target_faces = int(original_faces * (1.0 - reduction_factor))
            
            # 使用 fast_simplification (如果可用)
            simplified_mesh = mesh.simplify_quadric_decimation(face_count=target_faces)
            
            print(f"简化后网格: {len(simplified_mesh.faces)} 个面")
            return pv.wrap(simplified_mesh)
        
        except Exception as e:
            print(f"加载或简化网格失败: {e}。")
            # 在失败时返回一个空的 PyVista 网格对象，避免程序崩溃
            return pv.PolyData()

    def _read_raw_data(self):
        try:
            line = self.ble.get_data()
            if line is not None and (values := re.findall(r'\d+', line)) and len(values) == self.data_length:
                return np.array(values, dtype=float).reshape(self.num_sensors, *self.sensor_shape)
        except Exception as e:
            print(f"读取数据错误: {e}")
            pass
        return None

    def get_sensor_data(self):
        if (raw_data := self._read_raw_data()) is not None and self.calibration_data is not None:
            return np.maximum(raw_data - self.calibration_data, 0)
        return None


    def _calculate_force_vector(self, sensor_matrix):
        sensor_matrix = np.maximum(sensor_matrix, 0)
        total_pressure = np.sum(sensor_matrix)
        if total_pressure < self.MIN_PRESSURE_THRESHOLD: return np.array([0, 0, 1]), 0.0
        rows, cols = self.sensor_shape
        y_indices, x_indices = np.indices(self.sensor_shape)
        cx = np.sum(x_indices * sensor_matrix) / total_pressure
        cy = np.sum(y_indices * sensor_matrix) / total_pressure
        offset_x = cx - (cols - 1) / 2.0
        offset_y = cy - (rows - 1) / 2.0
        force_direction = np.array([offset_x, offset_y, 1.0])
        force_direction /= np.linalg.norm(force_direction)
        force_magnitude = self.log_scale_a * math.log(total_pressure) + self.log_scale_b
        return force_direction, np.clip(force_magnitude, self.MIN_ARROW_LENGTH, self.MAX_ARROW_LENGTH)

    def update_visuals(self):
        sensor_data = self.get_sensor_data()
        if sensor_data is None: 
            time.sleep(0.02)          # 等待20ms再读
            return

        # 更新热力图
        for i in range(self.num_sensors):
            data = sensor_data[i]
            max_value = data.max()
            interpolated = zoom(data, self.zoom_factor, order=3)
            self.heatmap_images[i].set_data(interpolated)
            self.heatmap_titles[i].set_text(f'Sensor {i+1} (Interpolated)\nMax: {max_value:.1f}')
            self.heatmap_canvases[i].draw()

        # 更新3D箭头和传感器平面
        for i, (name, fingertip_pos) in enumerate(self.fingertips.items()):
            # 更新箭头
            actor = self.arrows[name]
            f_dir, f_mag = self._calculate_force_vector(sensor_data[i])
            if f_mag > self.MIN_ARROW_LENGTH / 2: # 只有当力足够大时才显示
                actor.visibility = True
                # 更新箭头的位置、方向和大小
                new_arrow = pv.Arrow(start=fingertip_pos, direction=f_dir, scale=f_mag)
                actor.GetMapper().SetInputData(new_arrow)
            else:
                actor.visibility = False
            
            # 更新传感器曲面 - 整个半球面按九宫格方式显示原始9点数据
            data = sensor_data[i]  # 原始3x3数据，不进行插值
            
            surface_mesh = self.sensor_planes[name]['mesh']
            sphere_center = self.fingertips[name] + self.finger_offset[name]
            sphere_radius = self.finger_radius[name]
            
            # 为每个顶点分配对应的传感器值
            sensor_values = np.zeros(surface_mesh.n_points)
            points = surface_mesh.points
            
            for point_idx, point in enumerate(points):
                # 将3D点投影到2D平面 (使用x, y坐标) 
                relative_point = point - sphere_center
                proj_x = relative_point[0]
                proj_y = relative_point[1]
                
                # 标准化到[-1, 1]范围
                max_radius = sphere_radius * 0.8  # 稍微收缩边界
                norm_x = np.clip(proj_x / max_radius, -1, 1)
                norm_y = np.clip(proj_y / max_radius, -1, 1)
                
                # 映射到3x3网格 [0, 1, 2]
                grid_col = int((norm_x + 1) / 2 * 3)
                grid_row = int((norm_y + 1) / 2 * 3)
                
                # 确保在有效范围内
                grid_col = np.clip(grid_col, 0, 2)
                grid_row = np.clip(grid_row, 0, 2)
                
                # 分配对应的传感器值 - 逆时针旋转90度
                # 逆时针旋转90度变换: [row, col] -> [col, 2-row]
                rotated_row = grid_col
                rotated_col = 2 - grid_row
                sensor_values[point_idx] = data[rotated_row, rotated_col]
            
            # 更新曲面数据
            surface_mesh['sensor_data'] = sensor_values
            surface_mesh.set_active_scalars('sensor_data')
            
            # 强制更新渲染
            self.plotter.render()

    def run(self):
        print("蓝牙连接中...")
        self.ble.connect()
        
        if not self.calibrate():
            print("无法初始化传感器，将在无传感器模式下运行。")
        else:
            self.timer = QTimer(self)
            self.timer.timeout.connect(self.update_visuals)
            self.timer.start(30)     # 20 Hz
        
        self.show()

    def closeEvent(self, event):
        print("正在关闭程序...")
        
        # 停止定时器
        if hasattr(self, 'timer'):
            self.timer.stop()
        
        # 停止蓝牙连接
        if hasattr(self, 'ble') and self.ble.running:
            self.ble.stop()
            print("蓝牙已断开")
        
        # 关闭 PyVista 窗口
        if hasattr(self, 'plotter'):
            self.plotter.close()
        
        print("程序已退出")
        event.accept()



if __name__ == "__main__":
    
    ble_uuid = Tactile_Config.ble.notify_uuid
    ble_name = Tactile_Config.ble.name
    app = QApplication(sys.argv)
    visualizer = TactileSensorVisualizer(uuid=ble_uuid, ble_name=ble_name)
    visualizer.run()
    sys.exit(app.exec_())
