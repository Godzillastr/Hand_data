from modules.common.paths import ROOT, DEX_SOURCE_ROOT
from pathlib import Path  # 用于处理文件路径

import pytest  # Python测试框架
import yaml  # 用于解析YAML配置文件

from dex_retargeting.retargeting_config import RetargetingConfig  # 重定向配置解析类
from dex_retargeting.seq_retarget import SeqRetargeting  # 顺序重定向优化器类


# 各机器人手对应的vector重定向配置文件路径
VECTOR_CONFIG_DICT = {
    "allegro_right": "teleop/allegro_hand_right.yml",
    "allegro_left": "teleop/allegro_hand_left.yml",
    "shadow_right": "teleop/shadow_hand_right.yml",
    "svh_right": "teleop/schunk_svh_hand_right.yml",
    "leap_right": "teleop/leap_hand_right.yml",
    "ability_right": "teleop/ability_hand_right.yml",
    "ability_left": "teleop/ability_hand_left.yml",
}

# 各机器人手对应的位置重定向配置文件路径
POSITION_CONFIG_DICT = {
    "allegro_right": "offline/allegro_hand_right.yml",
    "shadow_right": "offline/shadow_hand_right.yml",
    "svh_right": "offline/schunk_svh_hand_right.yml",
    "leap_right": "offline/leap_hand_right.yml",
    "ability_right": "offline/ability_hand_right.yml",
}

# 各机器人手对应的DexPilot重定向配置文件路径
DEXPILOT_CONFIG_DICT = {
    "allegro_right": "teleop/allegro_hand_right_dexpilot.yml",
    "allegro_left": "teleop/allegro_hand_left_dexpilot.yml",
    "shadow_right": "teleop/shadow_hand_right_dexpilot.yml",
    "svh_right": "teleop/schunk_svh_hand_right_dexpilot.yml",
    "leap_right": "teleop/leap_hand_right_dexpilot.yml",
}

# 获取所有支持的机器人名称列表
ROBOT_NAMES = list(VECTOR_CONFIG_DICT.keys())


class TestRetargetingConfig:
    # 配置文件所在目录
    config_dir = DEX_SOURCE_ROOT / "src/dex_retargeting" / "configs"

    # 机器人URDF文件目录
    robot_dir = ROOT / "resources" / "robots" / "hands"

    # 设置默认URDF搜索路径
    RetargetingConfig.set_default_urdf_dir(str(robot_dir.absolute()))

    # 汇总所有类型的配置文件路径
    config_paths = (
        list(VECTOR_CONFIG_DICT.values())
        + list(POSITION_CONFIG_DICT.values())
        + list(DEXPILOT_CONFIG_DICT.values())
    )

    # 测试YAML配置文件是否能够正常解析和构建重定向器
    @pytest.mark.parametrize("config_path", config_paths)
    def test_path_config_parsing(self, config_path):
        config_path = self.config_dir / config_path  # 获取完整配置路径
        config = RetargetingConfig.load_from_file(config_path)  # 加载配置文件
        retargeting = config.build()  # 根据配置创建重定向对象
        assert isinstance(retargeting, SeqRetargeting)  # 检查对象类型是否正确

    # 测试从字符串字典加载单个重定向配置
    def test_dict_config_parsing(self):
        cfg_str = """
        type: position
        urdf_path: ability_hand/ability_hand_right.urdf
        wrist_link_name: "base_link"

        target_joint_names: ['index_q1', 'middle_q1', 'pinky_q1', 'ring_q1', 'thumb_q1', 'thumb_q2']
        target_link_names: [ "thumb_tip",  "index_tip", "middle_tip", "ring_tip", "pinky_tip" ]

        target_link_human_indices: [ 4, 8, 12, 16, 20 ]

        low_pass_alpha: 1
        """

        cfg_dict = yaml.safe_load(cfg_str)  # 将YAML字符串转换为字典
        config = RetargetingConfig.from_dict(cfg_dict)  # 从字典生成配置
        retargeting = config.build()  # 创建重定向对象
        assert isinstance(retargeting, SeqRetargeting)  # 检查类型

    # 测试多个配置字典同时加载
    def test_multi_dict_config_parsing(self):
        cfg_str = """
        - type: vector
          urdf_path: allegro_hand/allegro_hand_right.urdf
          wrist_link_name: "wrist"

          target_joint_names: null
          target_origin_link_names: [ "wrist", "wrist", "wrist", "wrist" ]
          target_task_link_names: [ "link_15.0_tip", "link_3.0_tip", "link_7.0_tip", "link_11.0_tip" ]
          scaling_factor: 1.6

          target_link_human_indices: [ [ 0, 0, 0, 0 ], [ 4, 8, 12, 16 ] ]

          low_pass_alpha: 0.2

        - type: DexPilot
          urdf_path: leap_hand/leap_hand_right.urdf
          wrist_link_name: "base"

          target_joint_names: null
          finger_tip_link_names: [ "thumb_tip_head", "index_tip_head", "middle_tip_head", "ring_tip_head" ]
          scaling_factor: 1.6

          low_pass_alpha: 0.2
        """

        cfg_dict_list = yaml.safe_load(cfg_str)  # 解析多个配置字典
        retargetings = []  # 保存多个重定向对象

        for cfg_dict in cfg_dict_list:
            config = RetargetingConfig.from_dict(cfg_dict)  # 创建配置对象
            retargeting = config.build()  # 构建重定向器
            retargetings.append(retargeting)  # 保存结果
            assert isinstance(retargeting, SeqRetargeting)  # 检查类型

    # 测试是否可以添加虚拟自由关节
    @pytest.mark.parametrize("config_path", POSITION_CONFIG_DICT.values())
    def test_add_dummy_joint(self, config_path):
        config_path = self.config_dir / config_path  # 获取配置文件路径

        override = {"add_dummy_free_joint": False}  # 不添加虚拟自由关节
        config = RetargetingConfig.load_from_file(config_path, override)
        retargeting = config.build()  # 构建重定向器

        robot = retargeting.optimizer.robot  # 获取机器人模型
        original_robot_dof = robot.dof  # 原始机器人自由度
        original_active_dof = len(
            retargeting.optimizer.target_joint_names
        )  # 激活关节数量

        override = {"add_dummy_free_joint": True}  # 添加虚拟自由关节
        config = RetargetingConfig.load_from_file(config_path, override)
        retargeting = config.build()  # 重新构建重定向器

        robot = retargeting.optimizer.robot  # 获取更新后的机器人模型

        # 添加虚拟自由关节后自由度增加6
        assert robot.dof == original_robot_dof + 6

        # 检查关节限制维度是否增加
        assert retargeting.joint_limits.shape == (original_active_dof + 6, 2)

        # 获取新增的虚拟关节名称
        dummy_joint_names = robot.dof_joint_names[:6]

        # 检查前6个关节是否为dummy关节
        for i in range(6):
            assert "dummy" in dummy_joint_names[i]
