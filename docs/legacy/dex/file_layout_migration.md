# 文件与目录迁移清单

本轮按功能实际迁移文件，目录定位见 [example/README.md](../example/README.md)。Python/Markdown 迁移前快照在 `/tmp/dex-functional-reorg-backup/`；该临时备份不属于仓库交付内容。

## 脚本迁移

| 原路径 | 新路径 |
| --- | --- |
| `example/vector_retargeting/single_hand_detector.py` | [example/common/single_hand_detector.py](../example/common/single_hand_detector.py) |
| `example/vector_retargeting/trajectory_io.py` | [example/common/trajectory_io.py](../example/common/trajectory_io.py) |
| `example/vector_retargeting/video_pipeline.py` | [example/common/video_pipeline.py](../example/common/video_pipeline.py) |
| `example/vector_retargeting/capture_webcam.py` | [example/video/capture_webcam.py](../example/video/capture_webcam.py) |
| `example/vector_retargeting/detect_human_from_video.py` | [example/video/detect_human_from_video.py](../example/video/detect_human_from_video.py) |
| `example/vector_retargeting/detect_and_visualize_from_video.py` | [example/video/detect_and_visualize_from_video.py](../example/video/detect_and_visualize_from_video.py) |
| `example/vector_retargeting/hand_detection_visualizer.py` | [example/visualization/hand_detection_visualizer.py](../example/visualization/hand_detection_visualizer.py) |
| `example/vector_retargeting/detect_from_video.py` | [example/offline/detect_from_video.py](../example/offline/detect_from_video.py) |
| `example/vector_retargeting/retarget_from_pickle.py` | [example/offline/retarget_from_pickle.py](../example/offline/retarget_from_pickle.py) |
| `example/vector_retargeting/video_gaiahand_sapien.py` | [example/offline/video_gaiahand_sapien.py](../example/offline/video_gaiahand_sapien.py) |
| `example/vector_retargeting/render_robot_hand.py` | [example/rendering/render_robot_hand.py](../example/rendering/render_robot_hand.py) |
| `example/vector_retargeting/render_robot_hand_with_human.py` | [example/rendering/render_robot_hand_with_human.py](../example/rendering/render_robot_hand_with_human.py) |
| `example/vector_retargeting/show_realtime_retargeting.py` | [example/teleoperation/show_realtime_retargeting.py](../example/teleoperation/show_realtime_retargeting.py) |
| `example/vector_retargeting/teleop_gaiahand_real.py` | [example/teleoperation/gaia/teleop_gaiahand_real.py](../example/teleoperation/gaia/teleop_gaiahand_real.py) |
| `example/vector_retargeting/teleop_gaiahand_real_min.py` | [example/teleoperation/gaia/teleop_gaiahand_real_min.py](../example/teleoperation/gaia/teleop_gaiahand_real_min.py) |
| `example/vector_retargeting/teleop_gaiahand_sapien.py` | [example/teleoperation/gaia/teleop_gaiahand_sapien.py](../example/teleoperation/gaia/teleop_gaiahand_sapien.py) |
| `example/vector_retargeting/teleop_gaiahand_rviz.py` | [example/teleoperation/gaia/teleop_gaiahand_rviz.py](../example/teleoperation/gaia/teleop_gaiahand_rviz.py) |
| `example/vector_retargeting/gaiahand_zero_on_start.py` | [example/teleoperation/gaia/gaiahand_zero_on_start.py](../example/teleoperation/gaia/gaiahand_zero_on_start.py) |
| `example/vector_retargeting/teleop_omnihand.py` | [example/teleoperation/omnihand/teleop_omnihand.py](../example/teleoperation/omnihand/teleop_omnihand.py) |
| `example/vector_retargeting/teleop_omnihand_postion.py` | [example/teleoperation/omnihand/teleop_omnihand_position.py](../example/teleoperation/omnihand/teleop_omnihand_position.py) |
| `example/vector_retargeting/export_thumb_tip.py` | [example/analysis/export_thumb_tip.py](../example/analysis/export_thumb_tip.py) |
| `example/vector_retargeting/export_thumb_tip_2d.py` | [example/analysis/export_thumb_tip_2d.py](../example/analysis/export_thumb_tip_2d.py) |
| `example/vector_retargeting/check_joint_limit.py` | [example/diagnostics/check_joint_limit.py](../example/diagnostics/check_joint_limit.py) |
| `example/vector_retargeting/show_zero_pose.py` | [example/diagnostics/show_zero_pose.py](../example/diagnostics/show_zero_pose.py) |
| `example/vector_retargeting/diagnose_robot_zero_pose.py` | [example/diagnostics/diagnose_robot_zero_pose.py](../example/diagnostics/diagnose_robot_zero_pose.py) |
| `example/vector_retargeting/tuina_omnihand_postion.py` | [example/experiments/tuina/tuina_omnihand_position.py](../example/experiments/tuina/tuina_omnihand_position.py) |
| `example/vector_retargeting/tuina_omnihand_vedio.py` | [example/experiments/tuina/tuina_omnihand_video.py](../example/experiments/tuina/tuina_omnihand_video.py) |
| `example/vector_retargeting/test.py` | [example/diagnostics/inspect_trajectory.py](../example/diagnostics/inspect_trajectory.py) |
| `example/profiling/generate_human_data_from_video.py` | [example/video/generate_human_data_from_video.py](../example/video/generate_human_data_from_video.py) |
| `example/profiling/publish_human_hand_skeleton_rviz.py` | [example/visualization/publish_human_hand_skeleton_rviz.py](../example/visualization/publish_human_hand_skeleton_rviz.py) |
| `example/profiling/detect_and_visualize_from_video.py` | [example/legacy/profiling_detect_and_visualize_from_video.py](../example/legacy/profiling_detect_and_visualize_from_video.py) |
| `teleop_gaiahand_sapien.py` | [example/legacy/teleop_gaiahand_sapien.py](../example/legacy/teleop_gaiahand_sapien.py) |

原根目录和示例目录的 Gaia SAPIEN 实现完全相同，现保留一份正式实现，另一个归入 legacy 作为转发入口。`postion`、`vedio` 已分别修正为 `position`、`video`。

## 数据与结果

| 原位置 | 新位置 |
| --- | --- |
| `example/vector_retargeting/data/` 中的人手视频 | `data/videos/` |
| 同目录中的 pickle | `data/trajectories/vector_retargeting/` |
| 同目录中的机械手渲染和调试视频 | `output/legacy/vector_retargeting/` |
| `example/vector_retargeting/output/` | `output/video/` |
| `example/profiling/output/` | `output/profiling/` |
| `example/profiling/profiling_output/` | pickle 到 `data/trajectories/profiling/`，视频到 `output/legacy/profiling/` |
| `data/allegro_joints.pkl` | `data/trajectories/legacy/allegro_joints.pkl` |
| `example/vector_retargeting/tuina2.zip` | `data/archives/tuina2.zip` |
| 根目录 Gaia 轨迹比较 PNG | `output/analysis/` |

45 个数据/媒体文件的路径和原始内容哈希记录于 [data/relocations.json](../data/relocations.json)。公共读取器可解析其中的旧输入路径，无需改写原 pickle 的元数据。

## 测试

测试分别归入 `tests/offline/`、`rendering/`、`teleoperation/`、`analysis/`、`diagnostics/`、`config/`、`core/`、`layout/` 和 `legacy/`。完整优化器矩阵位于 `tests/core/test_optimizer.py`。

## 旧命令

四个常用旧视频/渲染脚本保留在 `example/vector_retargeting/` 作为薄包装。新文档统一使用功能目录。其余入口使用上表的新路径。默认检测输出统一为 `output/video/`，分析输出为 `output/analysis/`，其余显式输出路径继续生效。
