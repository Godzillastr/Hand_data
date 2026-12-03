"""Gaia right-hand model for upstream mimic retargeters (kinematic use)."""
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import yaml
from scipy.spatial.transform import Rotation

FINGERS = ('thumb', 'index', 'middle', 'ring', 'little')


def _numbers(values):
    return ' '.join(format(float(v), '.16g') for v in values)


def _origin(element):
    if element is None:
        return dict(pos='0 0 0', quat='1 0 0 0')
    rpy = np.fromstring(element.get('rpy', '0 0 0'), sep=' ')
    xyzw = Rotation.from_euler('xyz', rpy).as_quat()
    return dict(pos=element.get('xyz', '0 0 0'), quat=_numbers(xyzw[[3,0,1,2]]))


def build_gaia_mjcf(urdf_path, output_dir):
    """Translate URDF transforms/limits/inertias/meshes without changing frames.

    Contact geometries are deliberately omitted: this model supplies FK for
    retargeting and is not a validated physical simulation of the real hand.
    """
    urdf_path = Path(urdf_path).expanduser().resolve()
    source = ET.parse(urdf_path).getroot()
    landmarks = yaml.safe_load((Path(__file__).with_name('configs') / 'gaia_landmarks.yaml').read_text())
    tip_offsets = landmarks['tip_offsets']
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    links = {link.get('name'): link for link in source.findall('link')}
    children = {}
    for joint in source.findall('joint'):
        children.setdefault(joint.find('parent').get('link'), []).append(joint)
    child_links = {j.find('child').get('link') for j in source.findall('joint')}
    roots = set(links) - child_links
    if roots != {'right_base_link'}:
        raise ValueError('Expected the right Gaia URDF rooted at right_base_link')
    model = ET.Element('mujoco', model='gaia_hand_right')
    ET.SubElement(model, 'compiler', angle='radian', balanceinertia='true')
    ET.SubElement(model, 'option', gravity='0 0 0')
    asset = ET.SubElement(model, 'asset')
    world = ET.SubElement(model, 'worldbody')
    attachment = ET.SubElement(world, 'body', name='arm_attachment')
    equality = ET.SubElement(model, 'equality')
    actuator = ET.SubElement(model, 'actuator')

    def add_link(name, parent, joint=None):
        attrs = dict(name=name)
        if joint is not None:
            attrs.update(_origin(joint.find('origin')))
        body = ET.SubElement(parent, 'body', **attrs)
        if joint is not None and joint.get('type') != 'fixed':
            if joint.get('type') != 'revolute':
                raise ValueError(f'Unsupported Gaia joint: {joint.get("type")}')
            limit = joint.find('limit')
            joint_range = f'{limit.get("lower")} {limit.get("upper")}'
            ET.SubElement(body, 'joint', name=joint.get('name'), type='hinge',
                          axis=joint.find('axis').get('xyz'), range=joint_range,
                          limited='true', damping='0.1')
            mimic = joint.find('mimic')
            if mimic is None:
                ET.SubElement(actuator, 'position', name=joint.get('name'),
                              joint=joint.get('name'), kp='1',
                              ctrllimited='true', ctrlrange=joint_range)
            else:
                ET.SubElement(equality, 'joint', joint1=joint.get('name'),
                              joint2=mimic.get('joint'),
                              polycoef=f'{mimic.get("offset", "0")} {mimic.get("multiplier", "1")} 0 0 0')
        link = links[name]
        for finger in FINGERS:
            if name == f'right_{finger}_link_4':
                offset = np.asarray(tip_offsets[finger], dtype=float)
                if offset.shape != (3,) or not np.isfinite(offset).all() or np.linalg.norm(offset) < 1e-6:
                    raise ValueError(f'Invalid nonzero distal tip offset for {finger}')
                ET.SubElement(body, 'site', name=f'right_{finger}_tip',
                              pos=_numbers(offset), size='0.002', rgba='1 0.2 0.2 1')
        inertial = link.find('inertial')
        if inertial is not None:
            inertia = inertial.find('inertia')
            ixx, iyy, izz, ixy, ixz, iyz = [float(inertia.get(k)) for k in
                                           ('ixx','iyy','izz','ixy','ixz','iyz')]
            tensor = np.array([[ixx,ixy,ixz],[ixy,iyy,iyz],[ixz,iyz,izz]])
            origin = inertial.find('origin')
            rpy = np.fromstring(origin.get('rpy', '0 0 0'), sep=' ') if origin is not None else np.zeros(3)
            rotation = Rotation.from_euler('xyz', rpy).as_matrix()
            tensor = rotation @ tensor @ rotation.T
            # Several supplied Gaia links have all-zero URDF inertias. MuJoCo
            # rejects these; a small positive inertia changes no FK transform.
            # This MJCF is explicitly for kinematic retargeting, not dynamics.
            if np.linalg.eigvalsh(tensor).min() <= 0:
                tensor = tensor + np.eye(3) * (1e-8 - min(0., np.linalg.eigvalsh(tensor).min()))
            ET.SubElement(body, 'inertial', mass=inertial.find('mass').get('value'),
                          pos=origin.get('xyz', '0 0 0') if origin is not None else '0 0 0',
                          fullinertia=_numbers([tensor[0,0],tensor[1,1],tensor[2,2],tensor[0,1],tensor[0,2],tensor[1,2]]))
        for index, visual in enumerate(link.findall('visual')):
            mesh = visual.find('geometry/mesh')
            if mesh is None:
                continue
            filename = mesh.get('filename')
            prefix = 'package://gaiahand20_right/'
            mesh_path = urdf_path.parent / filename[len(prefix):] if filename.startswith(prefix) else urdf_path.parent / filename
            if not mesh_path.is_file():
                raise FileNotFoundError(mesh_path)
            mesh_name = f'{name}_visual_{index}'
            ET.SubElement(asset, 'mesh', name=mesh_name, file=str(mesh_path), scale=mesh.get('scale', '1 1 1'))
            ET.SubElement(body, 'geom', type='mesh', mesh=mesh_name,
                          contype='0', conaffinity='0', group='1', mass='0',
                          rgba='0.25 0.55 0.85 1', **_origin(visual.find('origin')))
        for child in children.get(name, []):
            add_link(child.find('child').get('link'), body, child)

    add_link('right_base_link', attachment)
    path = output_dir / 'right_hand.xml'
    ET.indent(model)
    ET.ElementTree(model).write(path, encoding='utf-8', xml_declaration=True)
    return path


def create_gaia_hand(model_dir):
    """Create a genuine upstream RobotHandModel, including the 20×16 map."""
    from mimic_retargeter_lab.hand_models.robot_hand_base import RobotHandModel
    from mimic_retargeter_lab.types import Chirality, HandLandmark, MujocoLandmark
    import mujoco

    class GaiaHandModel(RobotHandModel):
        def __init__(self, robot_hand_base_path, chirality=Chirality.RIGHT):
            if chirality != Chirality.RIGHT:
                raise ValueError('Only Gaia right hand is configured')
            super().__init__(Path(robot_hand_base_path), chirality)
            self._native_model = mujoco.MjModel.from_xml_path(str(self.hand_model_path))
            self._qnames = [self._native_model.joint(i).name for i in range(self._native_model.njnt)]
            self._anames = [self._native_model.actuator(i).name for i in range(self._native_model.nu)]
            self.num_fingertips = 5
            self.num_qpos_dofs, self.num_actuated_dofs = len(self._qnames), len(self._anames)
            self._landmark_config = {
                HandLandmark.ARM_ATTACHMENT: MujocoLandmark('arm_attachment', 'body'),
                HandLandmark.WRIST: MujocoLandmark('right_base_link', 'body'),
            }
            for finger, semantic in zip(FINGERS, ('THUMB','INDEX','MIDDLE','RING','PINKY')):
                for suffix, link in [('BASE',1),('DP',4)]:
                    self._landmark_config[HandLandmark[f'{semantic}_{suffix}']] = MujocoLandmark(f'right_{finger}_link_{link}', 'body')
                self._landmark_config[HandLandmark[f'{semantic}_TIP']] = MujocoLandmark(f'right_{finger}_tip', 'site')
            self.tip_offsets = {finger:self._native_model.site(f'right_{finger}_tip').pos.tolist()
                                for finger in FINGERS}
            self.joint_map = self.compute_joint_map()
            self.create_mjx_kinematic_model()

        def get_qpos_joint_names(self):
            return list(self._qnames)

        def get_actuated_joint_names(self):
            return list(self._anames)

        def compute_joint_map(self):
            return self._build_joint_map_from_couplings([
                dict(parent=f'right_{f}_joint_3', children={f'right_{f}_joint_4': dict(mult=1.0)})
                for f in FINGERS[1:]
            ])

        def get_neutral_ctrl_pose(self):
            return np.array([.15 if n.endswith(('_2','_3','_4')) else 0.
                             for n in self._anames], dtype=np.float32)

        def get_neutral_qpos_pose(self):
            return self.joint_map @ self.get_neutral_ctrl_pose()

    # Upstream registry accepts string keys (its existing robot enum is a str Enum).
    from mimic_retargeter_lab.hand_models import ROBOT_HAND_REGISTRY
    ROBOT_HAND_REGISTRY['gaia_hand'] = GaiaHandModel
    return GaiaHandModel(Path(model_dir).expanduser().resolve())
