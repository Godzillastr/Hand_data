# 视频检测与离线重定向整理

> 此文记录第一轮流程整理；用户随后要求按功能实际迁移文件，当前路径以 [文件迁移清单](../../file_layout_migration.md) 为准。

用户选择的范围：重点整理视频检测与离线重定向流程。

## 流程与边界

提供两条相互兼容的流程：视频直接生成机器人轨迹；视频先生成带时间信息的人手轨迹，再使用同一份检测结果尝试不同机器人和算法。两条流程共享检测、参考量构造、轨迹读写代码。保留现有脚本入口和默认输出文件名；显式输出路径按调用者工作目录解释，不再截断目录。

核心优化器、真实机械手控制、推拿实验以及现有输入数据保持原状。公共代码留在示例目录，避免将 OpenCV、MediaPipe、SAPIEN 引入核心库。当前工作区包含大量尚未提交的用户成果，限定修改当前目录中的相关文件，不搬迁资源、不切换分支、不自动提交。

## 文件职责

- `example/vector_retargeting/trajectory_io.py`：读写及校验轨迹，兼容原始人手数组、`human_joint` 和 `human_data`，提供渲染时间线。
- `example/vector_retargeting/video_pipeline.py`：构建重定向器、按类型构造参考量、检测视频及释放资源、对已有关键点离线重定向。
- `detect_and_visualize_from_video.py`：机器人骨架调试绘制和 CLI。
- `detect_from_video.py`：保留无调试视频的旧 CLI 和 `retarget_video` 函数。
- `detect_human_from_video.py`：只检测人手，生成可复用的关键点轨迹。
- `retarget_from_pickle.py`：人手关键点轨迹到机器人轨迹，不重新检测视频。
- profiling 下两个检测入口：兼容包装，保留各自原有默认文件名。
- 两个渲染入口：读取统一轨迹，按关节名称映射，用源视频帧率输出，按时间线补齐漏检帧。

## 数据约定

新输出为 pickle 字典。`human_data` 是 `(N, 21, 3)` 人手关键点；`human_joint` 是过渡兼容别名；`data`（机器人轨迹存在时）是 `(N, dof)` 完整 qpos。`meta_data` 包含 `schema_version=1`、`fps`、`frame_indices`、`source_frame_count`、`hand_type`、源视频路径；机器人输出另含配置路径、重定向类型、关节名称、dof、position_scale。

只保存检测成功的样本，`frame_indices` 保留原始零基帧号。渲染缺失帧时保持最近有效姿态，首个有效帧之前使用首个姿态。旧文件没有时间信息时按连续帧、30 FPS 解释。人手点是 SingleHandDetector 输出的腕部局部 MANO 朝向坐标（米），并非相机世界坐标。

position 模式默认使用 1.4 倍腕部相对缩放，与现有 detect_from_video 行为一致，并提供 `--position-scale`。vector/dexpilot 缩放继续由机器人 YAML 配置决定。机器人和左右手选项统一使用核心枚举；配置不存在时明确报错。

## 错误与资源管理

输入打不开、输出写入器打不开、没有检测结果、数据维度或样本数量不一致均明确报错。所有视频资源在异常和正常退出时释放。禁止输出覆盖输入或 pickle 与视频输出使用同一路径。可用 `--max-frames` 对工作流做短视频检查。

## 验证与文档

先添加行为测试并观察失败，再实现。覆盖旧数据兼容、路径、左右手、position 缩放、漏检时间线、异常资源释放、对同一人手轨迹重复重定向以及渲染数据读取。用仓库现有视频完成 CPU 检测与实际重定向检查；图形渲染单独核实运行条件。

将引用已缺失渲染脚本的源码文本测试改为当前离线流程行为测试，profiling 文档改为现存入口。补中文离线指南，根 README 和示例 README 提供链接。生成结果集中建议放 `output/`，旧数据原位保留。

已知基线（实施前）：除 optimizer 测试外 55 passed、5 failed、1 skipped；5 项失败都引用缺失的 profiling 渲染脚本。pytest 需临时禁用外部 ROS 插件自动加载。
