"""Vidéo de relecture (lignes et temps tracés) et commande `traffic-agent evaluate`."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import yaml
from typer.testing import CliRunner

from traffic_agent.cli import app
from traffic_agent.config import LineConfig
from traffic_agent.review import LINE_COLOR, draw_review_overlay, write_review_video

LINES = [LineConfig(id="basse", x1=0.0, y1=0.75, x2=0.5, y2=0.75)]


def test_lignes_et_temps_traces_sans_modifier_l_original() -> None:
    frame = np.zeros((200, 100, 3), dtype=np.uint8)
    out = draw_review_overlay(frame, LINES, video_time_s=12.3)
    assert not frame.any()  # l'image d'origine est intacte
    assert tuple(out[150, 25]) == LINE_COLOR  # sur le segment
    assert not out[150, 90].any()  # au-delà du segment, rien n'est tracé
    assert out[:30, :].any()  # le temps est écrit en haut


@pytest.mark.slow
def test_video_h264_lisible(tmp_path: Path) -> None:
    import cv2

    if shutil.which("ffmpeg") is None:
        pytest.fail("ffmpeg absent : nécessaire pour la vidéo de relecture")
    frames = [np.full((64, 48, 3), i * 10, dtype=np.uint8) for i in range(10)]
    output = tmp_path / "relecture.mp4"
    write_review_video(iter(frames), fps=10.0, output=output)
    capture = cv2.VideoCapture(str(output))
    assert capture.get(cv2.CAP_PROP_FRAME_COUNT) == 10
    assert (capture.get(cv2.CAP_PROP_FRAME_WIDTH), capture.get(cv2.CAP_PROP_FRAME_HEIGHT)) == (
        48,
        64,
    )


def test_commande_evaluate(tmp_path: Path) -> None:
    events = tmp_path / "events.jsonl"
    rows = [("a", "in", "car"), ("a", "in", "car"), ("a", "in", "truck")]
    events.write_text(
        "".join(
            json.dumps(
                {
                    "camera_id": "cam",
                    "line_id": line,
                    "track_id": i,
                    "class_name": cls,
                    "direction": d,
                    "video_time_s": float(i),
                }
            )
            + "\n"
            for i, (line, d, cls) in enumerate(rows)
        ),
        encoding="utf-8",
    )
    truth = tmp_path / "truth.yaml"
    truth.write_text(
        yaml.safe_dump(
            {"video": "v.mp4", "camera_id": "cam", "counts": {"a": {"in": {"voiture": 4}}}}
        ),
        encoding="utf-8",
    )
    report = tmp_path / "rapport.json"
    result = CliRunner().invoke(
        app,
        ["evaluate", "--events", str(events), "--truth", str(truth), "--out", str(report)],
    )
    assert result.exit_code == 0, result.output
    assert "Réel 4" in result.output and "compté 3" in result.output
    assert "25.0 %" in result.output  # 1 véhicule manqué sur 4
    saved = json.loads(report.read_text(encoding="utf-8"))
    assert saved["absolute_error"] == 1
    assert saved["class_absolute_error"] == 3  # 4 voitures attendues, 2 comptées, 1 camion
