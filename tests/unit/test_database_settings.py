"""Paramètres de connexion à la base, sans base réelle."""

from pathlib import Path

import pytest

from traffic_agent.settings import DatabaseSettings, Settings


@pytest.fixture(autouse=True)
def environnement_isole(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Ni le fichier .env local ni les variables TA_ de la machine ne doivent influer."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TA_DATABASE_URL", raising=False)


def test_url_par_defaut_vise_la_base_locale_du_port_5433() -> None:
    url = DatabaseSettings().database_url.get_secret_value()
    assert url.startswith("postgresql+psycopg://")
    assert "127.0.0.1:5433" in url


def test_url_lue_dans_l_environnement(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TA_DATABASE_URL", "postgresql+psycopg://u:motdepasse@hote:5432/base")
    url = DatabaseSettings().database_url.get_secret_value()
    assert url == "postgresql+psycopg://u:motdepasse@hote:5432/base"


def test_le_mot_de_passe_n_apparait_pas_a_l_affichage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TA_DATABASE_URL", "postgresql+psycopg://u:motdepasse@hote:5432/base")
    settings = DatabaseSettings()
    assert "motdepasse" not in repr(settings)
    assert "motdepasse" not in str(settings.model_dump())


def test_les_parametres_de_l_api_heritent_de_ceux_de_la_base() -> None:
    assert issubclass(Settings, DatabaseSettings)
