# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = ["rapidocr-onnxruntime==1.4.4", "pillow>=10", "opencv-python>=4.8", "numpy>=1.24"]
# ///
"""本地图片与视频抽样 OCR。逐行输出 JSON，保留页序、时间和文字框，不判定违规。"""

import argparse
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
from rapidocr_onnxruntime import RapidOCR


def emit(**record):
    print(json.dumps(record, ensure_ascii=False), flush=True)


def recognize(engine, frame):
    result, _ = engine(frame)
    return [
        dict(text=text, score=round(float(score), 3),
             box=np.rint(points).astype(int).tolist())
        for points, text, score in result or []
    ]


def image(engine, path, page):
    with Image.open(path) as source:
        rgb = ImageOps.exif_transpose(source).convert("RGB")
        lines = recognize(engine, cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2BGR))
        emit(file=path.name, page=page, size=rgb.size, lines=lines,
             first_frame_only=getattr(source, "n_frames", 1) > 1)
    return bool(lines)


def video(engine, path, interval):
    cap = cv2.VideoCapture(str(path))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not cap.isOpened() or not math.isfinite(fps) or fps <= 0:
            raise ValueError("视频打不开或帧率未知，请检查格式并核对原片")
        expected = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        step = max(1, round(interval * fps))
        count = samples = readable = 0
        pending = None
        while True:
            ok, frame = cap.read()
            if ok:
                count += 1
                if (count - 1) % step:
                    pending = frame
                    continue
                pending = None
            elif pending is not None:
                # 收尾时补取未落在采样点上的最后一帧。
                frame = pending
            else:
                break
            lines = recognize(engine, frame)
            emit(file=path.name, seconds=round((count - 1) / fps, 3), lines=lines)
            samples += 1
            readable += bool(lines)
            if not ok:
                break
        if not count:
            raise ValueError("没有成功解码视频帧")
        short = 0 < count < expected
        emit(file=path.name, frames_read=count, frames_expected=expected,
             samples=samples, with_text=readable, possible_truncation=short,
             audio_checked=False)
        return readable > 0 and not short
    finally:
        cap.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", nargs="*", type=Path)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--interval", type=float, default=3, help="采样间隔秒数，0 为逐帧")
    args = parser.parse_args()
    if not args.images and not args.video:
        parser.error("至少提供一张图片或一个视频")
    if not math.isfinite(args.interval) or args.interval < 0:
        parser.error("间隔应为非负有限数值")
    engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    incomplete = False
    for page, path in enumerate(args.images, 1):
        try:
            if not image(engine, path, page):
                incomplete = True
        except Exception as exc:
            emit(file=path.name, page=page, error=str(exc))
            incomplete = True
    if args.video:
        try:
            if not video(engine, args.video, args.interval):
                incomplete = True
        except Exception as exc:
            emit(file=args.video.name, error=str(exc))
            incomplete = True
    return 1 if incomplete else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
