# Video Skeleton Style Implementation Plan

> 在当前会话内完成单项样式修改和视觉验证。

**Goal:** 让视频手部关键点默认使用用户参考图中的彩色线条和圆点。

**Architecture:** 在现有 `SingleHandDetector.draw_skeleton_on_image()` 内添加 `rainbow` 绘图分支，继续使用 MediaPipe 的 21 点连接关系，以 OpenCV 抗锯齿绘制。

**Tech Stack:** Python、MediaPipe、NumPy、OpenCV。

## Constraints

- 仅调整视频骨架样式，保持视频背景和数据接口。
- 保留显式 `white`、`default` 两种原样式。
- 可逆绘图变更采用人工视觉验证，不新增测试文件。

## Task: 彩色默认样式

**Files:** `modules/common/single_hand_detector.py`。

**Interface:** `draw_skeleton_on_image(image, keypoint_2d, style="rainbow")`，原地绘制并返回同一 BGR 图像。

- [x] 添加五指 BGR 配色；使用 `cv2.line(..., 3, cv2.LINE_AA)` 和 `cv2.circle(..., 5, color, -1, cv2.LINE_AA)`。
- [x] 将有限且在 `[0, 1]` 内、visibility/presence 不低于 0.5 的坐标转换为像素；跳过不可见点及关联连线。
- [x] 维持原 MediaPipe 拓扑、旧样式与检测逻辑。
- [x] 用项目 retargeting 解释器生成深色画布和实际视频帧预览，检查像素配色、返回对象、无效点跳过、背景保留与旧样式调用。
- [x] 查看最终预览，确认彩色连线、实心圆点和原视频背景；交付代码及预览路径。
