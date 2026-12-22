"""Extraction d'images floutées : cadence, doublons, manifeste, floutage avant écriture."""

import csv
from pathlib import Path

import cv2
import numpy as np
import pytest

from traffic_agent.dataset.extract import extract_frames, frame_step
from traffic_agent.privacy.anonymizer import AnonymizationReport


class PaintBlack:
    """Faux floutage : rend une image noire et compte un visage, pour tracer son passage."""

    def __init__(self) -> None:
        self.calls = 0

    def anonymize(self, frame: np.ndarray) -> tuple[np.ndarray, AnonymizationReport]:
        self.calls += 1
        return np.zeros_like(frame), AnonymizationReport(faces=1, plates=0, fallbacks=2)


def scene(seed: int) -> np.ndarray:
    """Image aléatoire : deux graines différentes donnent deux scènes différentes."""
    return np.random.default_rng(seed).integers(0, 256, (72, 128, 3), dtype=np.uint8)


@pytest.mark.parametrize(
    ("fps", "every_s", "step"), [(25, 2, 50), (30, 0.5, 15), (10, 0.01, 1), (29.97, 1, 30)]
)
def test_pas_d_echantillonnage(fps: float, every_s: float, step: int) -> None:
    assert frame_step(fps, every_s) == step


def test_frame_step_refuse_une_cadence_nulle() -> None:
    with pytest.raises(ValueError):
        frame_step(25, 0)


def test_images_ecrites_floutees_avec_le_temps_video(tmp_path: Path) -> None:
    anon = PaintBlack()
    frames = [(i, scene(i)) for i in (0, 50, 100)]
    result = extract_frames(frames, fps=25, video_id="vid", out_dir=tmp_path, anonymizer=anon)
    assert [f.time_s for f in result] == [0.0, 2.0, 4.0]
    assert [f.path.name for f in result] == [
        "vid_000000.0.jpg",
        "vid_000002.0.jpg",
        "vid_000004.0.jpg",
    ]
    for f in result:
        written = cv2.imread(str(f.path))
        assert written is not None and written.max() <= 8  # noir (compression JPEG près)
    assert anon.calls == 3


def test_doublons_ignores_avant_floutage(tmp_path: Path) -> None:
    anon = PaintBlack()
    frames = [(0, scene(1)), (50, scene(1)), (100, scene(2)), (150, scene(2)), (200, scene(1))]
    result = extract_frames(frames, fps=25, video_id="v", out_dir=tmp_path, anonymizer=anon)
    assert [f.time_s for f in result] == [0.0, 4.0, 8.0]
    assert anon.calls == 3  # aucun calcul inutile sur les doublons


def test_seuil_de_doublon_a_zero_garde_tout(tmp_path: Path) -> None:
    frames = [(0, scene(1)), (50, scene(1))]
    result = extract_frames(
        frames, fps=25, video_id="v", out_dir=tmp_path, anonymizer=PaintBlack(), dup_threshold=0
    )
    assert len(result) == 2


def test_manifeste(tmp_path: Path) -> None:
    extract_frames(
        [(0, scene(1)), (50, scene(2))],
        fps=25,
        video_id="v",
        out_dir=tmp_path,
        anonymizer=PaintBlack(),
    )
    with (tmp_path / "manifest.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert rows == [
        {
            "video_id": "v",
            "time_s": "0.0",
            "file": "v_000000.0.jpg",
            "faces": "1",
            "plates": "0",
            "fallbacks": "2",
        },
        {
            "video_id": "v",
            "time_s": "2.0",
            "file": "v_000002.0.jpg",
            "faces": "1",
            "plates": "0",
            "fallbacks": "2",
        },
    ]


def test_aucune_image_brute_sur_le_disque_si_le_floutage_echoue(tmp_path: Path) -> None:
    class Panne:
        def anonymize(self, frame: np.ndarray) -> tuple[np.ndarray, AnonymizationReport]:
            raise RuntimeError("modèle indisponible")

    with pytest.raises(RuntimeError):
        extract_frames([(0, scene(1))], fps=25, video_id="v", out_dir=tmp_path, anonymizer=Panne())
    assert list(tmp_path.glob("*.jpg")) == []
