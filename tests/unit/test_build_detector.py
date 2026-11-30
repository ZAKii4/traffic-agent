"""Construction du détecteur à partir des paramètres, sans charger de modèle ni lire de vidéo."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from traffic_agent.api.main import app
from traffic_agent.cli import app as cli_app
from traffic_agent.settings import DetectorSettings, Settings, get_settings
from traffic_agent.vision import detector as detector_module
from traffic_agent.vision import pipeline as pipeline_module

CONFIG = Path(__file__).parents[2] / "configs" / "cameras.yaml"


@pytest.fixture(autouse=True)
def environnement_isole(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Ni le fichier .env local ni les variables TA_ de la machine ne doivent influer."""
    monkeypatch.chdir(tmp_path)
    for name in (
        "TA_JWT_SECRET",
        "TA_API_PASSWORD",
        "TA_LOAD_MODEL",
        "TA_MODEL_WEIGHTS",
        "TA_MODEL_IMGSZ",
        "TA_MODEL_CONF",
        "TA_DEVICE",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def construits(monkeypatch: pytest.MonkeyPatch) -> list[DetectorSettings]:
    """Remplace build_detector et mémorise les paramètres reçus."""
    recus: list[DetectorSettings] = []

    def faux_build_detector(settings: DetectorSettings) -> object:
        recus.append(settings)
        return object()

    monkeypatch.setattr(detector_module, "build_detector", faux_build_detector)
    return recus


def test_les_parametres_du_detecteur_ne_demandent_aucun_secret() -> None:
    settings = DetectorSettings()
    assert settings.model_weights == "yolo26n.pt"
    assert (settings.model_imgsz, settings.model_conf, settings.device) == (1280, 0.25, None)


def test_les_parametres_de_l_api_heritent_de_ceux_du_detecteur() -> None:
    assert issubclass(Settings, DetectorSettings)


def test_build_detector_transmet_tous_les_parametres(monkeypatch: pytest.MonkeyPatch) -> None:
    appels: list[dict[str, object]] = []
    monkeypatch.setattr(detector_module, "YoloDetector", lambda **kwargs: appels.append(kwargs))
    detector_module.build_detector(
        DetectorSettings(model_weights="autre.pt", model_imgsz=640, model_conf=0.4, device="cpu")
    )
    assert appels == [{"weights": "autre.pt", "imgsz": 640, "conf": 0.4, "device": "cpu"}]


@pytest.mark.parametrize(
    ("options", "attendu"),
    [([], "depuis-env.pt"), (["--weights", "depuis-option.pt"], "depuis-option.pt")],
)
def test_la_cli_utilise_build_detector_et_l_option_prime(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    construits: list[DetectorSettings],
    options: list[str],
    attendu: str,
) -> None:
    monkeypatch.setenv("TA_MODEL_WEIGHTS", "depuis-env.pt")
    monkeypatch.setattr(pipeline_module, "count_video", lambda *args: iter([]))
    video = tmp_path / "factice.mp4"
    video.touch()
    args = ["count", "--video", str(video), "--camera", "demo-autoroute", "--config", str(CONFIG)]
    result = CliRunner().invoke(cli_app, args + options)
    assert result.exit_code == 0, result.output
    assert [s.model_weights for s in construits] == [attendu]


def test_l_api_construit_le_detecteur_au_demarrage(
    monkeypatch: pytest.MonkeyPatch, construits: list[DetectorSettings]
) -> None:
    monkeypatch.setenv("TA_JWT_SECRET", "secret-de-test-suffisamment-long-pour-hs256")
    monkeypatch.setenv("TA_API_PASSWORD", "mot-de-passe-de-test")
    get_settings.cache_clear()
    try:
        with TestClient(app) as client:
            assert client.get("/health").json() == {"status": "ok", "model_loaded": True}
    finally:
        get_settings.cache_clear()
    assert len(construits) == 1
