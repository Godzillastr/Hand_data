from modules.common.paths import ROOT, DEX_SOURCE_ROOT
from pathlib import Path
from time import time

import numpy as np
import pytest

from dex_retargeting.constants import (
    ROBOT_NAMES,
    get_default_config_path,
    RetargetingType,
    HandType,
    RobotName,
)
from dex_retargeting.optimizer import VectorOptimizer, PositionOptimizer, Optimizer
from dex_retargeting.retargeting_config import RetargetingConfig
from dex_retargeting.robot_wrapper import RobotWrapper


class TestOptimizer:
    """验证三类重定向优化器能否恢复由机器人自身生成的可达目标。"""

    np.set_printoptions(precision=4)
    config_dir = DEX_SOURCE_ROOT / "src/dex_retargeting" / "configs"
    robot_dir = ROOT / "resources" / "robots" / "hands"
    RetargetingConfig.set_default_urdf_dir(str(robot_dir.absolute()))
    DEXPILOT_ROBOT_NAMES = ROBOT_NAMES.copy()
    DEXPILOT_ROBOT_NAMES.remove(RobotName.ability)

    @staticmethod
    def sample_qpos(optimizer: Optimizer):
        """随机采样一组真值关节角，并生成偏离真值的优化初值。"""
        joint_eps = 1e-5
        robot = optimizer.robot
        adaptor = optimizer.adaptor
        joint_limit = robot.joint_limits

        # random_qpos 是用于生成目标位置/向量的真值姿态。
        random_qpos = np.random.uniform(joint_limit[:, 0], joint_limit[:, 1])
        if adaptor is not None:
            random_qpos = adaptor.forward_qpos(random_qpos)

        # init_qpos 是优化初值，故意给真值加入扰动，测试优化器是否能收敛回目标。
        init_qpos = np.clip(
            random_qpos + np.random.randn(robot.dof) * 0.5,
            joint_limit[:, 0] + joint_eps,
            joint_limit[:, 1] - joint_eps,
        )
        return random_qpos, init_qpos

    @staticmethod
    def compute_pin_qpos(
        optimizer: Optimizer, qpos: np.ndarray, fixed_qpos: np.ndarray
    ):
        """将优化出的目标关节和固定关节重新合成为 Pinocchio 使用的完整 qpos。"""
        adaptor = optimizer.adaptor
        full_qpos = np.zeros(optimizer.robot.model.nq)
        full_qpos[optimizer.idx_pin2target] = qpos
        full_qpos[optimizer.idx_pin2fixed] = fixed_qpos
        if adaptor is not None:
            full_qpos = adaptor.forward_qpos(full_qpos)
        return full_qpos

    @staticmethod
    def generate_vector_retargeting_data_gt(
        robot: RobotWrapper, optimizer: VectorOptimizer
    ):
        """用机器人自身的随机姿态生成向量重定向的可达真值目标。"""
        random_pin_qpos, init_qpos = TestOptimizer.sample_qpos(optimizer)
        robot.compute_forward_kinematics(random_pin_qpos)

        # 先取出所有参与计算的 link 位置，再按 origin/task 索引组合成目标向量。
        random_pos = np.array(
            [robot.get_link_pose(i)[:3, 3] for i in optimizer.computed_link_indices]
        )
        origin_pos = random_pos[optimizer.origin_link_indices]
        task_pos = random_pos[optimizer.task_link_indices]
        random_target_vector = task_pos - origin_pos

        return random_pin_qpos, init_qpos, random_target_vector

    @staticmethod
    def generate_position_retargeting_data_gt(
        robot: RobotWrapper, optimizer: PositionOptimizer
    ):
        """用机器人自身的随机姿态生成位置重定向的可达真值目标。"""
        random_pin_qpos, init_qpos = TestOptimizer.sample_qpos(optimizer)
        robot.compute_forward_kinematics(random_pin_qpos)

        # 目标位置来自机器人目标 link 的真实 FK 结果，因此理论上存在精确解。
        random_target_pos = np.array(
            [robot.get_link_pose(i)[:3, 3] for i in optimizer.target_link_indices]
        )

        return random_pin_qpos, init_qpos, random_target_pos

    @pytest.mark.parametrize("robot_name", ROBOT_NAMES)
    @pytest.mark.parametrize("hand_type", [name for name in HandType])
    def test_position_optimizer(self, robot_name, hand_type):
        """测试 PositionOptimizer 能否把目标 link 优化到给定 3D 位置附近。"""
        config_path = get_default_config_path(
            robot_name, RetargetingType.position, hand_type
        )

        # 以下参数仅为测试调整：关闭平滑正则，使误差主要反映单步 IK 优化能力。
        override = dict()
        override["normal_delta"] = 0
        config = RetargetingConfig.load_from_file(config_path, override)

        retargeting = config.build()
        assert isinstance(retargeting.optimizer, PositionOptimizer)

        robot: RobotWrapper = retargeting.optimizer.robot
        optimizer = retargeting.optimizer

        num_optimization = 100
        tic = time()
        errors = dict(pos=[], joint=[])
        np.random.seed(1)
        for i in range(num_optimization):
            # 从机器人自身随机姿态生成目标位置，避免不可达目标干扰优化器测试。
            random_qpos, init_qpos, random_target_pos = (
                self.generate_position_retargeting_data_gt(robot, optimizer)
            )
            # 非目标关节保持在生成真值时的角度，只优化 target_joint_names。
            fixed_qpos = random_qpos[optimizer.idx_pin2fixed]

            # SeqRetargeting 内部会把该初值作为 last_qpos 传给优化器。
            retargeting.set_qpos(init_qpos)

            # 输入目标 link 位置，求解对应的目标关节角。
            computed_qpos = retargeting.retarget(
                random_target_pos, fixed_qpos=fixed_qpos
            )[optimizer.idx_pin2target]

            # 用优化结果重新做正运动学，比较优化后的 link 位置和真值位置。
            robot.compute_forward_kinematics(
                self.compute_pin_qpos(optimizer, computed_qpos, fixed_qpos)
            )
            computed_target_pos = np.array(
                [robot.get_link_pose(i)[:3, 3] for i in optimizer.target_link_indices]
            )

            # 平均欧氏距离小于 1cm 视为位置重定向收敛成功。
            error = np.mean(
                np.linalg.norm(computed_target_pos - random_target_pos, axis=-1)
            )
            errors["pos"].append(error)

        tac = time()
        print(f"Mean optimization position error: {np.mean(errors['pos'])}")
        print(
            f"Retargeting computation for {robot_name.name} takes {tac - tic}s for {num_optimization} times"
        )
        assert np.mean(errors["pos"]) < 1e-2

    @pytest.mark.parametrize("robot_name", ROBOT_NAMES)
    @pytest.mark.parametrize("hand_type", [name for name in HandType])
    def test_vector_optimizer(self, robot_name, hand_type):
        """测试 VectorOptimizer 能否恢复 link 间相对向量。"""
        config_path = get_default_config_path(
            robot_name, RetargetingType.vector, hand_type
        )
        if config_path is None:
            return

        # 以下参数仅为测试调整；真实人手到机器人重定向时应使用配置文件默认值。
        # 这里关闭缩放与平滑正则，使目标向量直接来自同一机器人模型。
        override = dict()
        override["low_pass_alpha"] = 0
        override["scaling_factor"] = 1.0
        override["normal_delta"] = 0
        config = RetargetingConfig.load_from_file(config_path, override)

        retargeting = config.build()
        assert retargeting.optimizer.retargeting_type == "VECTOR"

        robot: RobotWrapper = retargeting.optimizer.robot
        optimizer = retargeting.optimizer

        num_optimization = 100
        tic = time()
        errors = dict(pos=[], joint=[])
        np.random.seed(1)
        for i in range(num_optimization):
            # 从机器人自身随机姿态生成目标向量，保证目标可达。
            random_qpos, init_qpos, random_target_vector = (
                self.generate_vector_retargeting_data_gt(robot, optimizer)
            )
            fixed_qpos = random_qpos[optimizer.idx_pin2fixed]

            # 这里直接调用 optimizer.retarget，因此初值只保留目标关节维度。
            init_qpos = init_qpos[optimizer.idx_pin2target]

            # 输入 link 间目标向量，求解目标关节角。
            computed_qpos = optimizer.retarget(
                random_target_vector, fixed_qpos=fixed_qpos, last_qpos=init_qpos[:]
            )

            # 用优化后的姿态重新计算 link 间向量，与真值向量做误差比较。
            robot.compute_forward_kinematics(
                self.compute_pin_qpos(optimizer, computed_qpos, fixed_qpos)
            )
            computed_pos = np.array(
                [robot.get_link_pose(i)[:3, 3] for i in optimizer.computed_link_indices]
            )
            computed_origin_pos = computed_pos[optimizer.origin_link_indices]
            computed_task_pos = computed_pos[optimizer.task_link_indices]
            computed_target_vector = computed_task_pos - computed_origin_pos

            # 平均向量误差小于 1cm，说明相对骨架几何被恢复。
            error = np.mean(
                np.linalg.norm(computed_target_vector - random_target_vector, axis=-1)
            )
            errors["pos"].append(error)

        tac = time()
        print(f"Mean optimization vector error: {np.mean(errors['pos'])}")
        print(
            f"Retargeting computation for {robot_name.name} takes {tac - tic}s for {num_optimization} times"
        )
        assert np.mean(errors["pos"]) < 1e-2

    @pytest.mark.parametrize("robot_name", DEXPILOT_ROBOT_NAMES)
    @pytest.mark.parametrize("hand_type", [name for name in HandType])
    def test_dexpilot_optimizer(self, robot_name, hand_type):
        """测试 DexPilotOptimizer 的投影向量目标是否可被优化恢复。"""
        config_path = get_default_config_path(
            robot_name, RetargetingType.dexpilot, hand_type
        )
        if config_path is None:
            return

        # 以下参数仅为测试调整；真实重定向时应保留默认缩放、滤波和平滑设置。
        override = dict()
        override["low_pass_alpha"] = 0
        override["scaling_factor"] = 1.0
        override["normal_delta"] = 0
        config = RetargetingConfig.load_from_file(config_path, override)

        retargeting = config.build()
        assert retargeting.optimizer.retargeting_type == "DEXPILOT"

        robot: RobotWrapper = retargeting.optimizer.robot
        optimizer = retargeting.optimizer

        num_optimization = 100
        tic = time()
        errors = dict(pos=[], joint=[])
        np.random.seed(1)
        for i in range(num_optimization):
            # DexPilot 也以 link 间向量为输入，这里复用向量真值生成流程。
            random_qpos, init_qpos, random_target_vector = (
                self.generate_vector_retargeting_data_gt(robot, optimizer)
            )
            fixed_qpos = random_qpos[optimizer.idx_pin2fixed]

            # 直接测试 optimizer，所以 last_qpos 需要裁剪到目标关节维度。
            init_qpos = init_qpos[optimizer.idx_pin2target]

            # 输入 DexPilot 向量目标，求解目标关节角。
            computed_qpos = optimizer.retarget(
                random_target_vector, fixed_qpos=fixed_qpos, last_qpos=init_qpos[:]
            )

            # 重新计算优化后向量，与真值向量比较。
            robot.compute_forward_kinematics(
                self.compute_pin_qpos(optimizer, computed_qpos, fixed_qpos)
            )
            computed_pos = np.array(
                [robot.get_link_pose(i)[:3, 3] for i in optimizer.computed_link_indices]
            )
            computed_origin_pos = computed_pos[optimizer.origin_link_indices]
            computed_task_pos = computed_pos[optimizer.task_link_indices]
            computed_target_vector = computed_task_pos - computed_origin_pos

            # DexPilot 投影会改变近距离指间向量的参考，但整体误差仍应保持在阈值内。
            error = np.mean(
                np.linalg.norm(computed_target_vector - random_target_vector, axis=-1)
            )
            errors["pos"].append(error)

        tac = time()
        print(
            f"Mean optimization vector error for DexPilot retargeting: {np.mean(errors['pos'])}"
        )
        print(
            f"Retargeting computation for {robot_name.name} takes {tac - tic}s for {num_optimization} times"
        )
        assert np.mean(errors["pos"]) < 1e-2
