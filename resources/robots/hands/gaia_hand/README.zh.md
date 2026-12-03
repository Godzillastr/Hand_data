# gaiahand20_right

[English](README.md)

右手 **Gaia Hand 20**（20 关节）的 URDF 描述包。ROS/catkin 包名与目录名为 **`gaiahand20_right`**。`<robot name="...">` 为 **`gaiahand20_right`**（与目录命名顺序一致）。连杆与关节名仍为 `right_*` 前缀。

## 主模型文件

- `urdf/gaiahand20_right.urdf` — 主 URDF
- `urdf/gaiahand20_right.csv` — 辅助数据（若存在）

## 配置

- `config/joint_names_right_gaiahand20.yaml` — 控制器关节名列表

## 启动文件（ROS）

- `launch/display.launch` — RViz 等显示
- `launch/gazebo.launch` — Gazebo 仿真

## 包元数据

- `package.xml`、`CMakeLists.txt` — catkin/ROS 包声明与构建入口

## 关于 Stellarobot

本 URDF 包由 **Stellarobot** 发布，为公司灵巧手官方模型资源的一部分。商业授权、再分发、硬件联调或定制型号等需求，请通过下列方式联系。

## 联系方式

- **邮箱：** [support@stellarobotic.com](mailto:support@stellarobotic.com)
