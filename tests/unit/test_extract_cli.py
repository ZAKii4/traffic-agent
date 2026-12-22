"""Commande `traffic-agent extract` et planche d'aperçu, sans modèle ni vidéo."""

from collections.abc import Iterator
from pathlib import Path

import cv2
import numpy as np
import pytest
from typer.testing import CliRunner

from traffic_agent.cli import app
from traffic_agent.dataset import extract as extract_module
from traffic_agent.dataset.preview import contact_sheet
from traffic_agent.privacy import anonymizer as anonymizer_module
from traffic_agent.privacy.anonymizer import AnonymizationReport
from traffic_agent.vision import detector as detector_module


class Identity:
    def anonymize(self, frame: np.ndarray) -> tuple[np.ndarray, AnonymizationReport]:
        return frame, AnonymizationReport(faces=1, plates=1, fallbacks=0)


def scene(seed: int) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, 256, (72, 128, 3), dtype=np.uint8)


@pytest.fixture
def sans_modele(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    for variable, nom in (("TA_FACE_WEIGHTS", "face.onnx"), ("TA_PLATE_WEIGHTS", "plate.onnx")):
        (tmp_path / nom).touch()
        monkeypatch.setenv(variable, str(tmp_path / nom))
    monkeypatch.setattr(detector_module, "build_detector", lambda settings: object())
    monkeypatch.setattr(
        anonymizer_module, "build_anonymizer", lambda privacy, vehicle_detector: Identity()
    )

    def fausse_video(path: Path, every_s: float) -> tuple[float, Iterator[tuple[int, np.ndarray]]]:
        return 25.0, iter([(0, scene(1)), (50, scene(2)), (100, scene(3))])

    monkeypatch.setattr(extract_module, "read_video_frames", fausse_video)


def videos(dossier: Path, *noms: str) -> list[Path]:
    dossier.mkdir(parents=True, exist_ok=True)
    chemins = [dossier / nom for nom in noms]
    for chemin in chemins:
        chemin.touch()
    return chemins


@pytest.mark.usefixtures("sans_modele")
def test_extrait_chaque_video_dans_son_dossier_avec_apercu(tmp_path: Path) -> None:
    videos(tmp_path / "raw", "a.mp4", "b.mp4", "notes.txt")
    result = CliRunner().invoke(
        app, ["extract", "--input-dir", str(tmp_path / "raw"), "--output", str(tmp_path / "out")]
    )
    assert result.exit_code == 0, result.output
    for video_id in ("a", "b"):
        dossier = tmp_path / "out" / video_id
        assert len(list(dossier.glob(f"{video_id}_*.jpg"))) == 3
        assert (dossier / "manifest.csv").exists()
        assert (dossier / "apercu.jpg").exists()
    assert not (tmp_path / "out" / "notes").exists()
    assert "6 images" in result.output


@pytest.mark.usefixtures("sans_modele")
def test_une_video_precise(tmp_path: Path) -> None:
    (video,) = videos(tmp_path, "seule.mp4")
    result = CliRunner().invoke(
        app, ["extract", "--video", str(video), "--output", str(tmp_path / "out"), "--no-preview"]
    )
    assert result.exit_code == 0, result.output
    assert len(list((tmp_path / "out" / "seule").glob("*.jpg"))) == 3  # pas d'aperçu


@pytest.mark.usefixtures("sans_modele")
def test_sans_video_ni_dossier_erreur(tmp_path: Path) -> None:
    result = CliRunner().invoke(app, ["extract", "--output", str(tmp_path / "out")])
    assert result.exit_code != 0


@pytest.mark.usefixtures("sans_modele")
def test_poids_de_floutage_absents_message_clair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TA_FACE_WEIGHTS", str(tmp_path / "absent.onnx"))
    (video,) = videos(tmp_path, "v.mp4")
    result = CliRunner().invoke(app, ["extract", "--video", str(video)])
    assert result.exit_code != 0
    assert "make models" in result.output


def test_planche_d_apercu(tmp_path: Path) -> None:
    chemins = []
    for i in range(5):
        chemin = tmp_path / f"{i}.jpg"
        cv2.imwrite(str(chemin), scene(i))
        chemins.append(chemin)
    sortie = contact_sheet(chemins, tmp_path / "apercu.jpg", columns=2, thumb_width=100)
    planche = cv2.imread(str(sortie))
    assert planche is not None
    hauteur_vignette = round(72 * 100 / 128)
    assert planche.shape[:2] == (3 * hauteur_vignette, 2 * 100)  # 5 images : 3 lignes de 2


def test_planche_vide_refusee(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        contact_sheet([], tmp_path / "apercu.jpg")
