"""Envoi de vidéos : refus qui interviennent avant toute écriture en base (sans PostgreSQL)."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from conftest import PASSWORD, SECRET, token
from fastapi.testclient import TestClient

from traffic_agent.api.deps import get_session_factory
from traffic_agent.api.main import app
from traffic_agent.settings import Settings, get_settings


def no_database() -> Callable[[], None]:
    """Fabrique de sessions qui échoue si la route essaie d'ouvrir une session."""

    def open_session() -> None:
        raise AssertionError("la base ne doit pas être utilisée pour ce refus")

    return open_session


@pytest.fixture
def upload_dir(client: TestClient, tmp_path: Path) -> Iterator[Path]:
    dossier = tmp_path / "uploads"
    app.dependency_overrides[get_session_factory] = no_database
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET,
        api_password=PASSWORD,
        load_model=False,
        upload_dir=str(dossier),
        max_video_mb=0.001,  # environ 1 Ko
    )
    yield dossier


def send(client: TestClient, content: bytes = b"x", content_type: str = "video/mp4", **form: str):  # type: ignore[no-untyped-def]
    data = {"camera_id": "demo-autoroute", **form}
    headers = {"Authorization": f"Bearer {token(client)}"}
    return client.post(
        "/api/v1/videos",
        files={"file": ("v.mp4", content, content_type)},
        data=data,
        headers=headers,
    )


def test_envoi_sans_jeton_refuse(client: TestClient) -> None:
    r = client.post(
        "/api/v1/videos",
        files={"file": ("v.mp4", b"x", "video/mp4")},
        data={"camera_id": "demo-autoroute"},
    )
    assert r.status_code == 401


def test_suivi_sans_jeton_refuse(client: TestClient) -> None:
    r = client.get("/api/v1/jobs/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 401


@pytest.mark.usefixtures("upload_dir")
def test_format_refuse(client: TestClient) -> None:
    r = send(client, b"%PDF", "application/pdf")
    assert r.status_code == 415
    assert r.headers["content-type"] == "application/problem+json"


def test_trop_lourd_refuse_sans_fichier_restant(client: TestClient, upload_dir: Path) -> None:
    r = send(client, b"x" * 2000)
    assert r.status_code == 413
    assert list(upload_dir.iterdir()) == []


@pytest.mark.usefixtures("upload_dir")
def test_camera_inconnue(client: TestClient) -> None:
    r = send(client, camera_id="inconnue")
    assert r.status_code == 422
    assert "inconnue" in r.json()["detail"]


@pytest.mark.usefixtures("upload_dir")
@pytest.mark.parametrize(
    ("recorded_at", "message"),
    [("2026-12-22T08:00:00", "fuseau"), ("2999-01-01T00:00:00+00:00", "futur")],
)
def test_recorded_at_refuse(client: TestClient, recorded_at: str, message: str) -> None:
    r = send(client, recorded_at=recorded_at)
    assert r.status_code == 422
    assert message in r.json()["detail"]


@pytest.mark.usefixtures("upload_dir")
def test_vide_illisible_supprimee(client: TestClient, upload_dir: Path) -> None:
    r = send(client, b"pas une video")
    assert r.status_code == 422
    assert r.json()["detail"] == "Vidéo illisible"
    assert list(upload_dir.iterdir()) == []


def test_job_id_mal_forme(client: TestClient) -> None:
    app.dependency_overrides[get_session_factory] = no_database
    r = client.get("/api/v1/jobs/pas-un-uuid", headers={"Authorization": f"Bearer {token(client)}"})
    assert r.status_code == 422
