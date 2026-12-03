# 单张图片身体关键点标注

`pose_image.py` 使用 MediaPipe Pose Landmarker（Tasks API）检测 33 个身体关键点，并把骨架直接画回原图。
入口只读一张静态图片，不连接设备、不做重定向，也不恢复已删除的视频动作提取链路。

```bash
# 默认输出 output/vision/<文件名>_pose.png
python3 workflow/vision/pose_image.py --input photo.jpg

# 指定输出路径，并在关键点旁标注 MediaPipe 序号
python3 workflow/vision/pose_image.py \
  --input photo.jpg \
  --output output/vision/photo_marked.jpg \
  --labels
```

输出目录不存在时自动创建。图片不可读、关键点模型缺失或未检测到人体时，不写文件并返回码 2；
正常时打印人数、关键点数和输出路径。默认输出为 PNG，`--output` 也可换 `.jpg`。

## 模型

默认模型由 `config/runtime.json` 的 `paths.pose_model` 指定，指向
`resources/models/pose_landmarker_full.task`（官方 float16 full 模型，约 9 MB）。
需要更快或更准时，可下载 lite/heavy 模型后用 `--model` 指定，或直接改配置：

```text
https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task
https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/latest/pose_landmarker_full.task
https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_heavy/float16/latest/pose_landmarker_heavy.task
```

## 参数

- `--input`：输入图片，必填。
- `--output`：输出图片，默认 `output/vision/<文件名>_pose.png`。
- `--model`：`.task` 模型路径，默认取配置。
- `--num-poses`：最多检测人数，默认 1。
- `--min-detection-confidence`：人体检测置信度，默认 0.5。
- `--min-visibility`：关键点可见度阈值，默认 0.5；低于阈值的点及其连线不绘制。
- `--line-width`、`--point-radius`：线宽与点半径。
- `--labels`：标注关键点序号。

解释器取自 `config/runtime.json` 的 `python.vision`（本机为 `anaconda3/envs/pose_detect`，已装 mediapipe 0.10.13、
OpenCV 与 NumPy），依赖另见 [requirements/vision.txt](../../requirements/vision.txt)。`--python` 可临时覆盖；
其他解释器需提供 Tasks API 的 `mediapipe.tasks.python.vision.PoseLandmarker`（0.10.13 与 1.x 均可）。

## 显示约定与边界

左侧身体用蓝色、右侧用橙色，中线和跨侧连线用白色；关键点带深色描边以便在复杂背景上辨认。
左右按 MediaPipe 定义，指被拍摄者自身的左右。超出画面的关键点不绘制。

标注只反映单帧 2D 检测：`world_landmarks` 不是真实平移，单目抖动、遮挡和多人重叠都会影响结果，
不能当作动捕或力/姿态真值使用。
