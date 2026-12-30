"""Tests unitaires des helpers visuels et d'export YAML de l'interface Streamlit."""

import cv2
import numpy as np
import pytest
import yaml

from traffic_agent.api.schemas import Detection
from traffic_agent.config import AppConfig, LineConfig
from traffic_agent.ui.drawing import camera_lines_to_yaml, draw_camera_lines, draw_detections


def blank_png(width: int = 200, height: int = 120) -> bytes:
    ok, encoded = cv2.imencode(".png", np.zeros((height, width, 3), dtype=np.uint8))
    assert ok
    return encoded.tobytes()


def test_draw_detections_modifie_l_image() -> None:
    raw = blank_png()
    detections = [Detection(class_name="car", confidence=0.92, box=(20.0, 30.0, 120.0, 90.0))]
    annotated = draw_detections(raw, detections)
    img = cv2.imdecode(np.frombuffer(annotated, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert img is not None
    assert img.shape == (120, 200, 3)
    assert img.sum() > 0


def test_draw_detections_image_illisible_leve_erreur() -> None:
    with pytest.raises(ValueError, match="illisible"):
        draw_detections(b"pas-une-image", [])


def test_draw_camera_lines_trace_les_segments() -> None:
    raw = blank_png()
    lines = [
        LineConfig(id="vers_camera", x1=0.05, y1=0.75, x2=0.45, y2=0.75),
        LineConfig(id="s_eloigne", x1=0.55, y1=0.45, x2=0.95, y2=0.45),
    ]
    preview = draw_camera_lines(raw, lines)
    img = cv2.imdecode(np.frombuffer(preview, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert img is not None
    assert img.sum() > 0


def test_camera_lines_to_yaml_produit_une_config_valide() -> None:
    lines = [LineConfig(id="vers_camera", x1=0.0, y1=0.7, x2=0.5, y2=0.7)]
    text = camera_lines_to_yaml("casablanca-test", "Pont test", lines, stride=2, classes=[2, 7])
    parsed = AppConfig.model_validate(yaml.safe_load(text))
    cam = parsed.camera("casablanca-test")
    assert cam.description == "Pont test"
    assert cam.stride == 2
    assert cam.classes == [2, 7]
    assert len(cam.lines) == 1
