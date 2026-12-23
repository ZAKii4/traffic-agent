"""Vidéo de relecture : lignes de comptage et temps tracés, pour compter à la main.

Sert à établir la vérité terrain avec exactement les lignes de la configuration. Aucune
détection n'est affichée : la personne qui compte ne doit pas être influencée par le modèle.
"""

import subprocess
from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np

from traffic_agent.config import LineConfig

LINE_COLOR = (0, 255, 255)  # jaune (BGR)
TEXT_COLOR = (255, 255, 255)


def draw_review_overlay(
    frame: np.ndarray, lines: list[LineConfig], video_time_s: float
) -> np.ndarray:
    """Copie de l'image avec les segments, leur nom et le temps de la vidéo."""
    out = frame.copy()
    height, width = out.shape[:2]
    thickness = max(2, width // 250)
    font_scale = max(0.4, width / 900)
    for line in lines:
        seg = line.to_pixels(width, height)
        p1, p2 = (round(seg.x1), round(seg.y1)), (round(seg.x2), round(seg.y2))
        cv2.line(out, p1, p2, LINE_COLOR, thickness)
        label_at = (min(p1[0], p2[0]) + 4, min(p1[1], p2[1]) - 8)
        cv2.putText(
            out, line.id, label_at, cv2.FONT_HERSHEY_SIMPLEX, font_scale, LINE_COLOR, 1, cv2.LINE_AA
        )
    cv2.putText(
        out,
        f"{video_time_s:7.1f} s",
        (8, int(28 * font_scale / 0.6)),
        cv2.FONT_HERSHEY_SIMPLEX,
        font_scale * 1.3,
        TEXT_COLOR,
        2,
        cv2.LINE_AA,
    )
    return out


def write_review_video(
    frames: Iterator[np.ndarray], fps: float, output: Path, ffmpeg: str = "ffmpeg"
) -> int:
    """Encode en H.264 (lisible dans QuickTime) via ffmpeg ; renvoie le nombre d'images."""
    first = next(frames, None)
    if first is None:
        raise ValueError("aucune image à écrire")
    height, width = first.shape[:2]
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        ffmpeg, "-v", "error", "-y",
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}", "-r", f"{fps}",
        "-i", "-",
        "-c:v", "libx264", "-crf", "23", "-pix_fmt", "yuv420p",
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
        str(output),
    ]  # fmt: skip
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    assert process.stdin is not None
    count = 0
    try:
        for frame in _chain(first, frames):
            process.stdin.write(np.ascontiguousarray(frame).tobytes())
            count += 1
    finally:
        process.stdin.close()
        code = process.wait()
    if code != 0:
        raise RuntimeError(f"ffmpeg a échoué (code {code})")
    return count


def _chain(first: np.ndarray, rest: Iterator[np.ndarray]) -> Iterator[np.ndarray]:
    yield first
    yield from rest


def review_frames(video: Path, lines: list[LineConfig]) -> tuple[float, Iterator[np.ndarray]]:
    """Images de la vidéo (rotation appliquée par OpenCV) avec les lignes et le temps."""
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise ValueError(f"vidéo illisible : {video}")
    fps = capture.get(cv2.CAP_PROP_FPS) or 25.0

    def frames() -> Iterator[np.ndarray]:
        index = 0
        try:
            while True:
                ok, frame = capture.read()
                if not ok:
                    return
                yield draw_review_overlay(frame, lines, index / fps)
                index += 1
        finally:
            capture.release()

    return fps, frames()
