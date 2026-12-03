# 实时遥操作与机械手示例

![teaser](images/vector_retargeting_teaser.webp)

### 推荐从这里开始

[视频检测与离线重定向完整指南](offline_video_workflow.md)提供从仓库根目录运行的命令：

- 直接处理视频：`detect_and_visualize_from_video.py`（轨迹 + 骨架调试视频）。
- 检测一次再复用：`detect_human_from_video.py` → `retarget_from_pickle.py`。
- 渲染结果：`render_robot_hand.py` / `render_robot_hand_with_human.py`。

旧 `detect_from_video.py` 仍可使用，公共逻辑统一在 `video_pipeline.py`，数据兼容读写在 `trajectory_io.py`。显式输出目录现在会按原路径保存。position 模式默认 `--position-scale 1.4`，vector/dexpilot 缩放由 YAML 配置决定。

以下 OmniHand 遥操作和实验说明保留原有用途；离线视频流程优先参考上述指南。

### OmniHand 2025 (O10)

本仓库已加入 [OmniHand 2025 (O10)](https://agibot.com)（10 主动 + 6 被动自由度灵巧手）支持。
模型文件（URDF + STL 网格）来自官方 `omnihand_description` 包，位于 `assets/robots/hands/omnihand/`。
重定向配置只优化 10 个主动关节，被动关节（mimic 耦合）由 `MimicJointKinematicAdaptor` 自动补全。

从视频生成 O10 右手关节轨迹（vector 遥操作）：

```shell
# 从仓库根目录运行
python3 example/offline/detect_from_video.py \
  --robot-name omnihand \
  --video-path data/videos/human_hand_video.mp4 \
  --retargeting-type vector \
  --hand-type right \
  --output-path output/offline/omnihand_right_joints.pkl
```

渲染生成的轨迹为视频：

```shell
python3 example/rendering/render_robot_hand.py \
  --pickle-path output/offline/omnihand_right_joints.pkl \
  --output-video-path output/rendering/omnihand_right.mp4 \
  --headless
```

左手请使用 `--hand-type left`。`--retargeting-type` 也支持 `position`（离线）与 `dexpilot`（带握拳先验）。
注意：O10 的 `scaling_factor`（默认 1.9）与渲染取景参数（`render_robot_hand.py` 中 `loader.scale = 1.3`）均为按成人手估算的初值，
若实际效果不理想可参考 `check_joint_limit.py` 微调。

### 实时遥操作真实 OmniHand 2025 (O10)

`teleop_omnihand.py` 从摄像头/视频实时检测人手，经 dex-retargeting 重定向后，
通过 [AGILINK OmniHand SDK](https://github.com/agibot-world/AGILINK-OmniHand-SDK) 下发到**真实机械手**。
关节角按 SDK 文档的 "Joint Angle I/O Order" 顺序（与 URDF/config 主动关节顺序一致）映射，
并裁剪到官方限位；退出时自动归零。

> **运行环境**：本程序依赖 dex-retargeting + mediapipe + cv2 + omnihand SDK，
> 请使用项目 conda 环境：`/home/dx/anaconda3/envs/dex_retarget/bin/python example/teleoperation/omnihand/teleop_omnihand.py ...`
> （或 `conda activate dex_retarget` 后用 `python3`）。

```shell
# 从仓库根目录运行
# 摄像头 + USB CDC 串口（本项目调试常用：/dev/ttyACM0，右手）
/home/dx/anaconda3/envs/dex_retarget/bin/python example/teleoperation/omnihand/teleop_omnihand.py \
  --hand-type right --device usb --uart-port /dev/ttyACM0

# 摄像头 + ZLG CANFD 适配器（右手）
python3 example/teleoperation/omnihand/teleop_omnihand.py --hand-type right --device zlgcan

# 视频文件 + SocketCAN（需先配置 can0）
python3 example/teleoperation/omnihand/teleop_omnihand.py --camera-path data/videos/human_hand_video.mp4 \
  --device socketcan --can-interface can0

# 不接硬件，仅打印 10 个主动关节角（联调/测试）
python3 example/teleoperation/omnihand/teleop_omnihand.py --hand-type right --dry-run

# 同时打开 SAPIEN 虚拟手同步可视化
python3 example/teleoperation/omnihand/teleop_omnihand.py --show
```

连接方式支持 `zlgcan / hcan / socketcan / rs485 / usb`，其它参数（`--hand-id`、`--canfd-device-id`、
`--canfd-channel-id`、`--can-interface`、`--uart-port`）与 SDK demo 一致。无显示环境可加 `--no-display`。
运行前请先用 SDK 自带的 `demo_set_angle.py -d usb --uart-port /dev/ttyACM0` 验证机械手连接与关节方向，再接入本程序。

**运动平滑**：两个 teleop 脚本都支持 `--smooth`（默认 0.15），它覆盖重定向内置的一阶 EMA 低通滤波系数
`alpha ∈ (0,1]`——`1.0`=不过滤（最灵敏），越小越平滑，可滤除 MediaPipe/重定向的高频抖动。例如：

```shell
# 更平滑（手感更稳，延迟略增）
python3 example/teleoperation/omnihand/teleop_omnihand.py --smooth 0.1
# 几乎不过滤（最跟手）
python3 example/teleoperation/omnihand/teleop_omnihand.py --smooth 0.8
```

**运行中实时调节**：打开可视化窗口后，按 `[` 增大平滑（alpha 减小，更稳）、按 `]` 减小平滑（alpha 增大，更跟手），
无需重启；当前 `smooth` 值实时显示在窗口左上角。

### 位置重定向版实时遥操作（`teleop_omnihand_position.py`）

与上面 `teleop_omnihand.py` 功能相同，但默认使用 **position 重定向**（离线配置 `configs/offline/omnihand_hand_{left,right}.yml`，
直接以指尖 3D 位置为目标）。人手 (MediaPipe, 米) 指尖到掌根约 0.10m，而 O10 约 0.19m，
因此默认按 `--scale 1.4` 把人手位置放大后再重定向（与 `detect_from_video.py` 的 position 分支一致），可用 `--scale` 微调。

```shell
# 从仓库根目录运行
# 摄像头 + USB CDC 串口（本项目调试常用：/dev/ttyACM0，右手，position 模式）
/home/dx/anaconda3/envs/dex_retarget/bin/python example/teleoperation/omnihand/teleop_omnihand_position.py \
  -t right -d usb --uart-port /dev/ttyACM0

# 不接硬件联调（打印角度，可调 --scale 观察指尖行程）
/home/dx/anaconda3/envs/dex_retarget/bin/python example/teleoperation/omnihand/teleop_omnihand_position.py \
  -t right --dry-run --scale 1.4
```

> 文件名已统一为 `teleop_omnihand_position.py`，位于 `example/teleoperation/omnihand/`。

### Generate the robot joint pose trajectory from our pre-recorded video

```shell
# 从仓库根目录运行
python3 example/offline/detect_from_video.py \
  --robot-name allegro \
  --video-path data/videos/human_hand_video.mp4 \
  --retargeting-type dexpilot \
  --hand-type right \
  --output-path data/trajectories/legacy/allegro_joints.pkl 
```

This command will output the joint trajectory as a pickle file at the `output_path`.

The pickle file is a python dictionary with two keys: `meta_data` and `data`. `meta_data`, a dictionary, includes
details about the robot, while `data`, a list, contains the robotic joint positions for each frame. For additional
options, refer to the help information. Note that the time cost here includes both the hand pose detection from video,
and the hand pose retargeting in single process mode.

```shell
python3 example/offline/detect_from_video.py --help
```

### Utilize the pickle file to produce a video of the robot

```shell
python3 example/rendering/render_robot_hand.py \
  --pickle-path data/trajectories/legacy/allegro_joints.pkl \
  --output-video-path output/rendering/allegro.mp4 \
  --headless
```

This command uses the data saved from the previous step to create a rendered video.

### Capture a Video Using Your Webcam

*The following instructions assume that your computer has a webcam connected.*

```bash
python3 example/video/capture_webcam.py --video-path output/video/my_human_hand_video.mp4
```

This command enables you to use your webcam to record a video saved in MP4 format. To stop recording, press `Esc` on your
keyboard.

### Real-time Visualization of Hand Retargeting via Webcam

```bash
pip install loguru
python3 example/teleoperation/show_realtime_retargeting.py \
  --robot-name allegro \
  --retargeting-type dexpilot \
  --hand-type right 
```

This process integrates the tasks described above. It involves capturing your hand movements through the webcam and
instantaneously displaying the retargeting outcomes in the SAPIEN viewer. Special thanks
to [@xbkaishui](https://github.com/xbkaishui) for contributing the initial pull request.







