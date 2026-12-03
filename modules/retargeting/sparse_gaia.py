"""Offline sparse-observation AKO adaptation for the supplied Gaia left URDF.

Only wrist-to-tip and thumb-to-tip objectives are observed. This is not full
AKO (no distal orientation term) or recovery of human joint angles. The
distance gates, pinch rescaling and weighted Huber convention follow
mimicrobotics/mimic_retargeter_lab AKORetargeter; FK and SLSQP are local.
"""
from pathlib import Path
import json
import struct
import xml.etree.ElementTree as ET

import numpy as np
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from scipy.spatial import ConvexHull

FINGERS = ('thumb', 'index', 'middle', 'ring', 'little')
UNIT_SCALE = {'mm': .001, 'cm': .01, 'm': 1.}


def validate_mapping(mapping):
    if mapping.get('hand') != 'left' or mapping.get('unit') not in UNIT_SCALE:
        raise ValueError('必须明确选择左手和坐标单位 mm/cm/m')
    back = mapping.get('back_ids', [])
    fingers = mapping.get('fingers', {})
    if set(fingers) != set(FINGERS) or len(back) != 3:
        raise ValueError('需要三个手背 ID 和完整五指 ID 映射')
    ids = list(back) + [fingers[f] for f in FINGERS]
    if any(type(i) is not int for i in ids) or len(set(ids)) != 8:
        raise ValueError('八个点的 ID 必须是互不重复的整数')
    idx = mapping.get('calibration_frame')
    if type(idx) is not int or idx < 0:
        raise ValueError('标定帧必须是非负整数')


def load_session(session):
    path = Path(session).resolve() / 'mocap_raw.jsonl'
    times, frames, numbers = [], [], []
    with path.open() as stream:
        for row, line in enumerate(stream, 1):
            record = json.loads(line)
            timestamp = int(record['received_monotonic_ns'])
            markers = {}
            for marker in record['data']['markers']:
                marker_id = int(marker['id'])
                point = np.array([marker[k] for k in 'xyz'], dtype=float)
                if marker_id in markers or not np.isfinite(point).all():
                    raise ValueError(f'第 {row} 行含重复 ID 或非有限坐标')
                markers[marker_id] = point
            if times and timestamp < times[-1]:
                raise ValueError(f'第 {row} 行接收时间倒退')
            times.append(timestamp)
            frames.append(markers)
            numbers.append(int(record['data']['frame_number']))
    if not times:
        raise ValueError('动捕记录为空')
    stamps = np.asarray(times, dtype=np.int64)
    return dict(times=(stamps - stamps[0]) / 1e9, frames=frames,
                frame_numbers=np.asarray(numbers), source=path)


def _triangle_ok(points):
    a, b = points[1] - points[0], points[2] - points[0]
    lengths = np.linalg.norm(a) * np.linalg.norm(b)
    return lengths > 1e-10 and np.linalg.norm(np.cross(a, b)) / lengths > .05


def hand_local_tips(reference_back, current_back, tips, max_edge_change_m=.003):
    """Return tips relative to cluster centroid, in calibration-world axes."""
    ref, cur, tips = [np.asarray(x, dtype=float) for x in (reference_back, current_back, tips)]
    if ref.shape != (3, 3) or cur.shape != (3, 3) or tips.ndim != 2 or tips.shape[1] != 3:
        raise ValueError('手背三点和指尖坐标形状错误')
    if not all(np.isfinite(x).all() for x in (ref, cur, tips)):
        raise ValueError('手背或指尖含非有限坐标')
    if not _triangle_ok(ref) or not _triangle_ok(cur):
        raise ValueError('手背三点重合或近似共线，不能确定姿态')
    pairs = [(0, 1), (0, 2), (1, 2)]
    edge_error = max(abs(np.linalg.norm(ref[i] - ref[j]) - np.linalg.norm(cur[i] - cur[j]))
                     for i, j in pairs)
    if edge_error > max_edge_change_m:
        raise ValueError(f'手背三角形边长变化 {edge_error * 1000:.1f} mm，超过阈值')
    u, _, vt = np.linalg.svd((ref - ref.mean(0)).T @ (cur - cur.mean(0)))
    rotation = vt.T @ np.diag([1, 1, np.linalg.det(vt.T @ u.T)]) @ u.T
    return (tips - cur.mean(0)) @ rotation, float(edge_error)


def fit_similarity(source, target):
    """Fit target = scale * source @ rotation.T + translation, det(R)=+1."""
    source, target = np.asarray(source), np.asarray(target)
    if source.shape != (5, 3) or target.shape != (5, 3):
        raise ValueError('标定需要五对指尖')
    if not np.isfinite(source).all() or not np.isfinite(target).all():
        raise ValueError('标定指尖含非有限坐标')
    x, y = source - source.mean(0), target - target.mean(0)
    if np.linalg.svd(x, compute_uv=False)[1] < 1e-5:
        raise ValueError('标定指尖近似共线，请选张手帧')
    u, singular, vt = np.linalg.svd(x.T @ y)
    sign = np.array([1, 1, np.linalg.det(vt.T @ u.T)])
    rotation = vt.T @ np.diag(sign) @ u.T
    scale = float(np.dot(singular, sign) / np.sum(x * x))
    if not .1 <= scale <= 10:
        raise ValueError(f'标定尺度 {scale:.4g} 异常，请检查坐标单位和指尖映射')
    translation = target.mean(0) - scale * source.mean(0) @ rotation.T
    error = np.linalg.norm(scale * source @ rotation.T + translation - target, axis=1)
    return dict(scale=scale, rotation=rotation.tolist(), translation=translation.tolist(),
                rms_m=float(np.sqrt(np.mean(error**2))), per_finger_error_m=error.tolist())


def points_for_mapping(frame, mapping):
    ids = list(mapping['back_ids']) + [mapping['fingers'][f] for f in FINGERS]
    missing = set(ids) - frame.keys()
    if missing:
        raise ValueError(f'缺少点 {sorted(missing)}')
    xyz = np.array([frame[i] for i in ids]) * UNIT_SCALE[mapping['unit']]
    return xyz[:3], xyz[3:]


def origin_transform(element):
    transform = np.eye(4)
    if element is not None:
        transform[:3, 3] = np.fromstring(element.get('xyz', '0 0 0'), sep=' ')
        transform[:3, :3] = Rotation.from_euler(
            'xyz', np.fromstring(element.get('rpy', '0 0 0'), sep=' ')).as_matrix()
    return transform


def mesh_triangles(path):
    """Read the binary STL supplied with Gaia; ASCII STL is also accepted."""
    raw = Path(path).read_bytes()
    count = struct.unpack_from('<I', raw, 80)[0] if len(raw) >= 84 else 0
    if len(raw) == 84 + count * 50:
        dtype = np.dtype([('normal', '<f4', (3,)), ('vertices', '<f4', (3, 3)), ('attr', '<u2')])
        return np.frombuffer(raw, dtype=dtype, count=count, offset=84)['vertices'].astype(float)
    vertices = [list(map(float, line.split()[1:])) for line in raw.decode().splitlines()
                if line.strip().startswith('vertex ')]
    return np.asarray(vertices).reshape(-1, 3, 3)


class GaiaModel:
    """URDF FK, named 20x16 mimic map, limits and analytic tip Jacobians."""
    def __init__(self, urdf):
        self.urdf = Path(urdf).resolve()
        source = ET.parse(self.urdf).getroot()
        self.links = {link.get('name'): link for link in source.findall('link')}
        all_joints = source.findall('joint')
        roots = set(self.links) - {j.find('child').get('link') for j in all_joints}
        if roots != {'left_base_link'}:
            raise ValueError('需要以 left_base_link 为根的 Gaia 左手 URDF')
        self.joints = []
        def visit(parent):
            for j in all_joints:
                if j.find('parent').get('link') == parent:
                    self.joints.append(j)
                    visit(j.find('child').get('link'))
        visit('left_base_link')
        self.moving = [j for j in self.joints if j.get('type') != 'fixed']
        if any(j.get('type') != 'revolute' for j in self.moving):
            raise ValueError('仅支持 Gaia revolute/fixed 关节')
        self.joint_names = [j.get('name') for j in self.moving]
        self.control_names = [j.get('name') for j in self.moving if j.find('mimic') is None]
        self.joint_map = np.zeros((len(self.moving), len(self.control_names)))
        self.bias = np.zeros(len(self.moving))
        limits = np.array([[float(j.find('limit').get(k)) for k in ('lower', 'upper')]
                           for j in self.moving])
        self.bounds = np.array([limits[self.joint_names.index(n)] for n in self.control_names])
        for i, j in enumerate(self.moving):
            mimic = j.find('mimic')
            if mimic is None:
                self.joint_map[i, self.control_names.index(j.get('name'))] = 1
            else:
                parent = self.joint_names.index(mimic.get('joint'))
                if parent >= i:
                    raise ValueError('mimic 母关节必须先于子关节')
                mult, offset = float(mimic.get('multiplier', '1')), float(mimic.get('offset', '0'))
                self.joint_map[i] = mult * self.joint_map[parent]
                self.bias[i] = mult * self.bias[parent] + offset
                columns = np.flatnonzero(self.joint_map[i])
                if len(columns) != 1:
                    raise ValueError('不支持复杂 mimic 映射')
                column = columns[0]
                induced = np.sort((limits[i] - self.bias[i]) / self.joint_map[i, column])
                self.bounds[column] = [max(self.bounds[column, 0], induced[0]),
                                       min(self.bounds[column, 1], induced[1])]
        if np.any(self.bounds[:, 0] > self.bounds[:, 1]):
            raise ValueError('mimic 与主动关节限位冲突')
        self.neutral = np.clip(np.zeros(len(self.control_names)), *self.bounds.T)
        self.tip_offsets, self.visuals = {}, []
        for name, link in self.links.items():
            for visual in link.findall('visual'):
                mesh = visual.find('geometry/mesh')
                if mesh is None:
                    continue
                filename = mesh.get('filename')
                if filename.startswith('package://'):
                    relative = Path(filename.split('/', 3)[3])
                    candidates = [self.urdf.parent / relative, self.urdf.parent.parent / relative]
                else:
                    candidates = [self.urdf.parent / filename]
                path = next((p for p in candidates if p.is_file()), None)
                if path is None:
                    raise FileNotFoundError(filename)
                triangles = mesh_triangles(path) * np.fromstring(mesh.get('scale', '1 1 1'), sep=' ')
                origin = origin_transform(visual.find('origin'))
                triangles = triangles @ origin[:3, :3].T + origin[:3, 3]
                # A closed convex envelope keeps playback responsive without
                # the holes caused by dropping arbitrary STL faces. This is
                # display geometry only; original vertices define tip proxies.
                vertices = np.unique(triangles.reshape(-1, 3), axis=0)
                hull = ConvexHull(vertices)
                self.visuals.append((name, vertices[hull.simplices]))
                for finger in FINGERS:
                    if name == f'left_{finger}_link_4':
                        vertices = np.unique(triangles.reshape(-1, 3), axis=0)
                        self.tip_offsets[finger] = vertices[vertices[:, 0] >= vertices[:, 0].max() - .002].mean(0)
        if set(self.tip_offsets) != set(FINGERS):
            raise ValueError('URDF 缺少五指末节网格，无法建立指尖代理')
        self._origin = {j.get('name'): origin_transform(j.find('origin')) for j in self.joints}
        self._axes = {j.get('name'): np.fromstring(j.find('axis').get('xyz'), sep=' ')
                      for j in self.moving}

    def full_angles(self, controls):
        return self.joint_map @ np.asarray(controls) + self.bias

    def fk(self, controls):
        angles = self.full_angles(controls)
        transforms = {'left_base_link': np.eye(4)}
        ancestors = {'left_base_link': []}
        axes, pivots = {}, {}
        for joint in self.joints:
            name = joint.get('name')
            parent, child = joint.find('parent').get('link'), joint.find('child').get('link')
            transform = transforms[parent] @ self._origin[name]
            chain = list(ancestors[parent])
            if joint.get('type') != 'fixed':
                i = self.joint_names.index(name)
                axis = self._axes[name] / np.linalg.norm(self._axes[name])
                axes[i], pivots[i] = transform[:3, :3] @ axis, transform[:3, 3].copy()
                transform[:3, :3] = transform[:3, :3] @ Rotation.from_rotvec(axis * angles[i]).as_matrix()
                chain.append(i)
            transforms[child], ancestors[child] = transform, chain
        tips, jacobians = [], []
        for finger in FINGERS:
            link = f'left_{finger}_link_4'
            transform = transforms[link]
            tip = transform[:3, :3] @ self.tip_offsets[finger] + transform[:3, 3]
            jac = np.zeros((3, len(self.control_names)))
            for i in ancestors[link]:
                jac += np.outer(np.cross(axes[i], tip - pivots[i]), self.joint_map[i])
            tips.append(tip); jacobians.append(jac)
        return np.asarray(tips), np.asarray(jacobians), transforms


class SparseAKO:
    """Bounded sparse AKO objectives with analytic gradients, radians/metres."""
    def __init__(self, model, velocity_weight=.03, position_weight=.02):
        self.model = model
        self.previous = model.neutral.copy()
        self.velocity_weight, self.position_weight = velocity_weight, position_weight
        self.config = dict(epsilon_1=.02, epsilon_2=.01, huber_delta=.02,
                           velocity_weight=velocity_weight, position_weight=position_weight,
                           wrist_weights=[10, 1, 1, 1, 1], pinch_weights=[10]*4)

    def objective(self, q, targets, weights):
        tips, jac, _ = self.model.fk(q)
        vectors = np.concatenate((tips, tips[1:] - tips[:1]))
        jacobians = np.concatenate((jac, jac[1:] - jac[:1]))
        differences = vectors - targets
        errors = np.sqrt(np.sum(differences**2, axis=1) + 1e-12)
        delta = self.config['huber_delta']
        def huber(x):
            return np.where(abs(x) < delta, .5*x*x/delta, abs(x)-.5*delta)
        def dhuber(x):
            return np.clip(x/delta, -1., 1.)
        scaled = weights * errors
        gradient = np.einsum('i,ij,ijk->k', dhuber(scaled)*weights/errors, differences, jacobians)
        pos = self.position_weight * (q-self.model.neutral)
        vel = self.velocity_weight * (q-self.previous)
        loss = huber(scaled).sum() + huber(pos).sum() + huber(vel).sum()
        gradient += self.position_weight*dhuber(pos) + self.velocity_weight*dhuber(vel)
        return float(loss), gradient

    def solve(self, tips):
        tips = np.asarray(tips, dtype=float)
        if tips.shape != (5, 3) or not np.isfinite(tips).all():
            raise ValueError('优化需要五个有限的目标指尖，单位 m')
        pinch = tips[1:] - tips[:1]
        distances = np.linalg.norm(pinch, axis=1)
        eps1, eps2 = self.config['epsilon_1'], self.config['epsilon_2']
        new_distances = np.where(distances < eps2, 0., np.where(distances > eps1, distances,
                                eps1 / (eps1-eps2) * (distances-eps2)))
        pinchtargets = pinch * (new_distances / np.maximum(distances, 1e-8))[:, None]
        wrist_gate = 1 / (1 + np.exp(np.clip(-10*(distances.min()-eps1), -60, 60)))
        pinch_gates = 1 / (1 + np.exp(np.clip(10*(distances-eps1), -60, 60)))
        weights = np.r_[np.array(self.config['wrist_weights'])*wrist_gate,
                        np.array(self.config['pinch_weights'])*pinch_gates]
        targets = np.concatenate((tips, pinchtargets))
        result = minimize(self.objective, self.previous, args=(targets, weights), jac=True,
                          method='SLSQP', bounds=self.model.bounds,
                          options=dict(ftol=1e-9, maxiter=150))
        valid = bool(result.success and np.isfinite(result.x).all() and np.isfinite(result.fun))
        if valid:
            self.previous = result.x.copy()
        error = float(np.linalg.norm(self.model.fk(result.x)[0]-tips, axis=1).mean())
        return dict(valid=valid, controls=result.x.copy() if valid else np.full_like(result.x, np.nan),
                    tip_error_m=error, iterations=int(result.nit), status=str(result.message))
