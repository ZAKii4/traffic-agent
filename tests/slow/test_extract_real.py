"""Tests lents : vraie lecture vidéo et vrais modèles de floutage (exclus par défaut).

Lancer avec `make test-slow`. Les tests sur modèles sont sautés si `make models` n'a pas été fait.
"""

from pathlib import Path

import cv2
import numpy as np
import pytest

from traffic_agent.dataset.extract import read_video_frames
from traffic_agent.privacy.anonymizer import build_anonymizer
from traffic_agent.settings import PrivacySettings

pytestmark = pytest.mark.slow

ROOT = Path(__file__).parents[2]


def test_lecture_video_ne_decode_que_les_images_a_extraire(tmp_path: Path) -> None:
    chemin = tmp_path / "synthetique.avi"
    writer = cv2.VideoWriter(str(chemin), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for i in range(35):
        writer.write(np.full((48, 64, 3), i * 7, dtype=np.uint8))
    writer.release()
    fps, frames = read_video_frames(chemin, every_s=1.0)
    indices = [index for index, _ in frames]
    assert fps == pytest.approx(10)
    assert indices == [0, 10, 20, 30]


def test_video_illisible(tmp_path: Path) -> None:
    faux = tmp_path / "faux.mp4"
    faux.write_bytes(b"pas une video")
    with pytest.raises(ValueError):
        read_video_frames(faux, every_s=1.0)


class SansVehicule:
    names = {0: "objet"}

    def detect(self, frame: np.ndarray):  # type: ignore[no-untyped-def]
        import supervision as sv

        return sv.Detections.empty()


def test_les_vrais_modeles_de_floutage_tournent() -> None:
    privacy = PrivacySettings(
        face_weights=str(ROOT / "models/face.onnx"), plate_weights=str(ROOT / "models/plate.onnx")
    )
    if not (Path(privacy.face_weights).is_file() and Path(privacy.plate_weights).is_file()):
        pytest.skip("Poids absents : lancer `make models`")
    anonymizer = build_anonymizer(privacy, SansVehicule())
    image = np.full((720, 1280, 3), 127, dtype=np.uint8)  # image unie : rien à flouter
    floue, rapport = anonymizer.anonymize(image)
    assert rapport.total == 0
    assert np.array_equal(floue, image)
