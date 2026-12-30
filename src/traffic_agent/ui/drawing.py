"""Annotation d'images (détections, lignes de comptage) et génération YAML pour l'UI."""

from __future__ import annotations

from collections.abc import Sequence

import cv2
import numpy as np
import yaml

from traffic_agent.api.schemas import Detection
from traffic_agent.config import CameraConfig, LineConfig

# Couleurs BGR par classe COCO
CLASS_COLORS: dict[str, tuple[int, int, int]] = {
    "car": (60, 200, 80),
    "truck": (0, 140, 255),
    "bus": (255, 160, 40),
    "motorcycle": (220, 80, 220),
    "bicycle": (255, 220, 40),
}
DEFAULT_COLOR = (0, 255, 255)
LINE_PALETTE: tuple[tuple[int, int, int], ...] = (
    (0, 255, 255),  # jaune
    (255, 200, 0),  # cyan
    (80, 255, 80),  # vert
    (80, 120, 255),  # orange-rouge
)


def _decode_image(image_bytes: bytes) -> np.ndarray:
    buf = np.frombuffer(image_bytes, dtype=np.uint8)
    frame = cv2.imdecode(buf, cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError("Image illisible")
    return frame


def _encode_png(frame: np.ndarray) -> bytes:
    ok, encoded = cv2.imencode(".png", frame)
    if not ok:
        raise RuntimeError("Encodage PNG impossible")
    return encoded.tobytes()


def draw_detections(image_bytes: bytes, detections: Sequence[Detection]) -> bytes:
    """Dessine les boîtes et étiquettes renvoyées par `/api/v1/count/image` sur l'image."""
    frame = _decode_image(image_bytes)
    height, width = frame.shape[:2]
    thickness = max(2, min(width, height) // 300)
    font_scale = max(0.45, min(width, height) / 1100)

    for det in detections:
        x1, y1, x2, y2 = (round(v) for v in det.box)
        color = CLASS_COLORS.get(det.class_name, DEFAULT_COLOR)
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, thickness)
        label = f"{det.class_name} {det.confidence:.0%}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
        top = max(th + 6, y1)
        cv2.rectangle(frame, (x1, top - th - 6), (x1 + tw + 6, top), color, -1)
        cv2.putText(
            frame,
            label,
            (x1 + 3, top - 4),
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            (15, 15, 15),
            1,
            cv2.LINE_AA,
        )
    return _encode_png(frame)


def draw_camera_lines(image_bytes: bytes, lines: Sequence[LineConfig]) -> bytes:
    """Trace des lignes de comptage relatives (0..1) sur une image de prévisualisation."""
    frame = _decode_image(image_bytes)
    height, width = frame.shape[:2]
    thickness = max(2, min(width, height) // 250)
    radius = max(4, thickness * 2)
    font_scale = max(0.5, min(width, height) / 900)

    for index, line in enumerate(lines):
        color = LINE_PALETTE[index % len(LINE_PALETTE)]
        seg = line.to_pixels(width, height)
        p1 = (round(seg.x1), round(seg.y1))
        p2 = (round(seg.x2), round(seg.y2))
        cv2.line(frame, p1, p2, color, thickness)
        cv2.circle(frame, p1, radius, color, -1)
        cv2.circle(frame, p2, radius, color, -1)
        label_pos = (min(p1[0], p2[0]) + 6, max(20, min(p1[1], p2[1]) - 10))
        cv2.putText(
            frame,
            line.id,
            label_pos,
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            color,
            2,
            cv2.LINE_AA,
        )
    return _encode_png(frame)


def camera_lines_to_yaml(
    camera_id: str,
    description: str,
    lines: Sequence[LineConfig],
    *,
    stride: int = 1,
    classes: Sequence[int] = (1, 2, 3, 5, 7),
) -> str:
    """Valide une configuration de caméra et produit le bloc YAML prêt pour `cameras.yaml`."""
    camera = CameraConfig(
        id=camera_id.strip(),
        description=description.strip(),
        stride=stride,
        classes=list(classes),
        lines=list(lines),
    )
    payload = {"cameras": [camera.model_dump()]}
    return yaml.safe_dump(payload, sort_keys=False, allow_unicode=True)
