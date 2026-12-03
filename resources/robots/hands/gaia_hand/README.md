# gaiahand20_right

[简体中文](README.zh.md)

URDF package for the **right Gaia Hand 20** (20-DOF) dexterous hand. ROS/catkin package and directory name: **`gaiahand20_right`**. `<robot name="...">` is **`gaiahand20_right`** (same order as the folder). Link/joint names keep the `right_*` prefix for hardware mapping.

## Model files

- `urdf/gaiahand20_right.urdf` — Main URDF
- `urdf/gaiahand20_right.csv` — Optional companion data

## Configuration

- `config/joint_names_right_gaiahand20.yaml` — Ordered controller joint names

## ROS launch files

- `launch/display.launch` — RViz-oriented display
- `launch/gazebo.launch` — Gazebo simulation

## Package metadata

- `package.xml`, `CMakeLists.txt` — catkin/ROS package manifest and build entry points

## About Stellarobot

This URDF package is published by **Stellarobot** as part of our dexterous-hand model assets. For licensing, redistribution, hardware integration, or custom variants, please use the contact below.

## Contact

- **Email:** [support@stellarobotic.com](mailto:support@stellarobotic.com)
