"""Tests de l'API avec un faux détecteur : aucun modèle n'est chargé."""

import pytest
from conftest import PASSWORD, SECRET, png_bytes, token
from fastapi.testclient import TestClient

from traffic_agent.api.main import app
from traffic_agent.settings import Settings, get_settings


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok", "model_loaded": False}


def test_mauvais_mot_de_passe_refuse(client: TestClient) -> None:
    r = client.post("/api/v1/auth/token", data={"username": "admin", "password": "faux"})
    assert r.status_code == 401


def test_comptage_sans_jeton_refuse(client: TestClient) -> None:
    r = client.post("/api/v1/count/image", files={"file": ("a.png", png_bytes(), "image/png")})
    assert r.status_code == 401


def test_jeton_invalide_refuse(client: TestClient) -> None:
    r = client.post(
        "/api/v1/count/image",
        files={"file": ("a.png", png_bytes(), "image/png")},
        headers={"Authorization": "Bearer faux.jeton.jwt"},
    )
    assert r.status_code == 401


def test_comptage_ne_garde_que_les_vehicules(client: TestClient) -> None:
    r = client.post(
        "/api/v1/count/image",
        files={"file": ("a.png", png_bytes(), "image/png")},
        headers={"Authorization": f"Bearer {token(client)}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert body["by_class"] == {"car": 1, "truck": 1}


def test_format_refuse(client: TestClient) -> None:
    r = client.post(
        "/api/v1/count/image",
        files={"file": ("a.pdf", b"%PDF-1.4", "application/pdf")},
        headers={"Authorization": f"Bearer {token(client)}"},
    )
    assert r.status_code == 415


def test_image_illisible(client: TestClient) -> None:
    r = client.post(
        "/api/v1/count/image",
        files={"file": ("a.png", b"pas une image", "image/png")},
        headers={"Authorization": f"Bearer {token(client)}"},
    )
    assert r.status_code == 422


def test_image_trop_lourde(client: TestClient) -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET, api_password=PASSWORD, load_model=False, max_image_mb=0.0001
    )
    r = client.post(
        "/api/v1/count/image",
        files={"file": ("a.png", png_bytes() * 10, "image/png")},
        headers={"Authorization": f"Bearer {token(client)}"},
    )
    assert r.status_code == 413


def test_secret_trop_court_refuse() -> None:
    with pytest.raises(ValueError, match="32"):
        Settings(jwt_secret="court", api_password=PASSWORD)
