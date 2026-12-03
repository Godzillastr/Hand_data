"""Draw MediaPipe body keypoints on one still image.

Run through ``workflow/vision/pose_image.py``. ``cv2`` and ``mediapipe`` are
imported lazily so ``--help`` and argument parsing work without them.
"""

# Keep direct-file execution independent of the current working directory.
if __package__ in (None, ""):
    import sys as _sys
    from pathlib import Path as _Path

    _sys.path.insert(0, str(_Path(__file__).resolve().parents[2]))

import argparse
import sys
from pathlib import Path

from modules.common.paths import OUTPUT_ROOT, resource_path

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_full/float16/latest/pose_landmarker_full.task"
)

# BlazePose topology: 33 points with head, shoulders, elbows, wrists, hand
# points, hips, knees, ankles, heels and foot indices.
CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8), (9, 10),
    (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21), (17, 19),
    (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24),
    (23, 25), (25, 27), (27, 29), (29, 31), (27, 31),
    (24, 26), (26, 28), (28, 30), (30, 32), (28, 32),
)

LEFT_INDICES = frozenset({1, 2, 3, 7, 9, 11, 13, 15, 17, 19, 21, 23, 25, 27, 29, 31})
RIGHT_INDICES = frozenset({4, 5, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30, 32})

# BGR colors: left side blue, right side orange, midline white.
LEFT_COLOR = (235, 140, 40)
RIGHT_COLOR = (40, 120, 240)
MIDLINE_COLOR = (245, 245, 245)
OUTLINE_COLOR = (40, 40, 40)


def landmark_color(index):
    if index in LEFT_INDICES:
        return LEFT_COLOR
    if index in RIGHT_INDICES:
        return RIGHT_COLOR
    return MIDLINE_COLOR


def draw_pose_landmarks(
    image,
    poses,
    *,
    connections=CONNECTIONS,
    line_width=3,
    point_radius=4,
    min_visibility=0.5,
    labels=False,
):
    """Draw normalized landmarks on a BGR image and return a new image."""
    import cv2

    height, width = image.shape[:2]
    overlay = image.copy()
    annotated = image.copy()

    for pose in poses:
        points = {}
        for index, landmark in enumerate(pose):
            visibility = getattr(landmark, "visibility", None)
            visibility = 1.0 if visibility is None else float(visibility)
            if visibility < min_visibility:
                continue
            x = int(round(float(landmark.x) * width))
            y = int(round(float(landmark.y) * height))
            if 0 <= x < width and 0 <= y < height:
                points[index] = (x, y)
        for start, end in connections:
            if start not in points or end not in points:
                continue
            color = landmark_color(start)
            if color != landmark_color(end):
                color = MIDLINE_COLOR
            cv2.line(overlay, points[start], points[end], color, line_width, cv2.LINE_AA)

    cv2.addWeighted(overlay, 0.6, annotated, 0.4, 0, dst=annotated)

    for pose in poses:
        for index, landmark in enumerate(pose):
            visibility = getattr(landmark, "visibility", None)
            visibility = 1.0 if visibility is None else float(visibility)
            if visibility < min_visibility:
                continue
            x = int(round(float(landmark.x) * width))
            y = int(round(float(landmark.y) * height))
            if not (0 <= x < width and 0 <= y < height):
                continue
            color = landmark_color(index)
            cv2.circle(annotated, (x, y), point_radius + 1, OUTLINE_COLOR, -1, cv2.LINE_AA)
            cv2.circle(annotated, (x, y), point_radius, color, -1, cv2.LINE_AA)
            if labels:
                position = (x + point_radius + 3, y - point_radius - 2)
                cv2.putText(annotated, str(index), position, cv2.FONT_HERSHEY_SIMPLEX,
                            0.4, OUTLINE_COLOR, 2, cv2.LINE_AA)
                cv2.putText(annotated, str(index), position, cv2.FONT_HERSHEY_SIMPLEX,
                            0.4, color, 1, cv2.LINE_AA)

    return annotated


def detect_body_landmarks(
    image_bgr,
    model_path,
    *,
    num_poses=1,
    min_detection_confidence=0.5,
):
    """Return normalized landmark lists for every detected person."""
    import cv2
    import mediapipe as mp
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision

    options = vision.PoseLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=num_poses,
        min_pose_detection_confidence=min_detection_confidence,
    )
    landmarker = vision.PoseLandmarker.create_from_options(options)
    try:
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        result = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        return [list(pose) for pose in result.pose_landmarks]
    finally:
        landmarker.close()


def build_parser():
    parser = argparse.ArgumentParser(description="在单张图片上标出 MediaPipe 身体关键点")
    parser.add_argument("--input", required=True, help="输入图片路径")
    parser.add_argument("--output", help="输出图片路径，默认 output/vision/<文件名>_pose.png")
    parser.add_argument("--model", help="Pose Landmarker .task 模型路径，默认取 config/runtime.json")
    parser.add_argument("--num-poses", type=int, default=1, help="最多检测人数，默认 1")
    parser.add_argument("--min-detection-confidence", type=float, default=0.5,
                        help="人体检测置信度阈值，默认 0.5")
    parser.add_argument("--min-visibility", type=float, default=0.5,
                        help="关键点可见度阈值，默认 0.5")
    parser.add_argument("--line-width", type=int, default=3, help="骨架线宽，默认 3")
    parser.add_argument("--point-radius", type=int, default=4, help="关键点半径，默认 4")
    parser.add_argument("--labels", action="store_true", help="在关键点旁标注 MediaPipe 序号")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.num_poses < 1:
        parser.error("--num-poses 必须至少为 1")
    if args.line_width < 1 or args.point_radius < 1:
        parser.error("--line-width 和 --point-radius 必须至少为 1")
    for name in ("min_detection_confidence", "min_visibility"):
        value = getattr(args, name)
        if not 0 <= value <= 1:
            parser.error("--" + name.replace("_", "-") + " 必须在 0 到 1 之间")

    input_path = Path(args.input).expanduser()
    if not input_path.is_file():
        print(f"输入图片不存在：{input_path}", file=sys.stderr)
        return 2

    model_path = Path(args.model).expanduser() if args.model else resource_path("pose_model")
    if not model_path.is_file():
        print(
            f"缺少 Pose Landmarker 模型：{model_path}\n"
            f"可下载 pose_landmarker_lite/full/heavy.task 放到该路径，例如：\n  {MODEL_URL}",
            file=sys.stderr,
        )
        return 2

    output_path = (
        Path(args.output).expanduser()
        if args.output
        else OUTPUT_ROOT / "vision" / f"{input_path.stem}_pose.png"
    )

    import cv2

    image = cv2.imread(str(input_path))
    if image is None:
        print(f"无法读取图片：{input_path}", file=sys.stderr)
        return 2

    poses = detect_body_landmarks(
        image,
        model_path,
        num_poses=args.num_poses,
        min_detection_confidence=args.min_detection_confidence,
    )
    if not poses:
        print(f"未检测到人体，未生成标注图片：{input_path}", file=sys.stderr)
        return 2

    annotated = draw_pose_landmarks(
        image,
        poses,
        line_width=args.line_width,
        point_radius=args.point_radius,
        min_visibility=args.min_visibility,
        labels=args.labels,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(output_path), annotated):
        print(f"无法写入图片（检查扩展名）：{output_path}", file=sys.stderr)
        return 2

    print(f"检测到 {len(poses)} 人，每人 {len(poses[0])} 个关键点；已保存 {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
