"""Paramètres du floutage, sans modèle."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from traffic_agent.settings import PrivacySettings


@pytest.fixture(autouse=True)
def environnement_isole(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    for name in ("TA_FACE_WEIGHTS", "TA_PLATE_WEIGHTS", "TA_PLATE_FALLBACK_MIN_PX"):
        monkeypatch.delenv(name, raising=False)


def test_valeurs_par_defaut() -> None:
    settings = PrivacySettings()
    assert settings.face_weights == "models/face.onnx"
    assert settings.plate_weights == "models/plate.onnx"
    assert settings.plate_fallback_min_px == 80
    assert settings.box_padding == 0.15


def test_lues_dans_l_environnement(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TA_PLATE_FALLBACK_MIN_PX", "120")
    assert PrivacySettings().plate_fallback_min_px == 120


@pytest.mark.parametrize("variable", ["TA_PLATE_FALLBACK_MIN_PX", "TA_BOX_PADDING"])
def test_valeurs_negatives_refusees(monkeypatch: pytest.MonkeyPatch, variable: str) -> None:
    monkeypatch.setenv(variable, "-1")
    with pytest.raises(ValidationError):
        PrivacySettings()
