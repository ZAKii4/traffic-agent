"""Routes /api/v1/cameras : authentification, liste et détail d'une caméra."""

from pathlib import Path

from conftest import PASSWORD, SECRET, token
from fastapi.testclient import TestClient

from traffic_agent.api.errors import PROBLEM_MEDIA_TYPE
from traffic_agent.api.main import app
from traffic_agent.settings import Settings, get_settings


def test_liste_sans_jeton_refusee(client: TestClient) -> None:
    assert client.get("/api/v1/cameras").status_code == 401


def test_detail_sans_jeton_refuse(client: TestClient) -> None:
    assert client.get("/api/v1/cameras/demo-autoroute").status_code == 401


def test_lister_cameras_par_defaut(client: TestClient) -> None:
    r = client.get("/api/v1/cameras", headers={"Authorization": f"Bearer {token(client)}"})
    assert r.status_code == 200
    body = r.json()
    ids = [cam["id"] for cam in body["items"]]
    assert body["total"] == len(body["items"])
    assert "demo-autoroute" in ids
    assert "lissasfa-passerelle" in ids


def test_detail_camera_existante(client: TestClient) -> None:
    r = client.get(
        "/api/v1/cameras/demo-autoroute",
        headers={"Authorization": f"Bearer {token(client)}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == "demo-autoroute"
    assert body["stride"] == 1
    assert body["classes"] == [1, 2, 3, 5, 7]
    assert [line["id"] for line in body["lines"]] == ["vers_camera", "s_eloigne"]


def test_camera_inconnue_renvoie_404_rfc9457(client: TestClient) -> None:
    r = client.get(
        "/api/v1/cameras/camera-inexistante",
        headers={"Authorization": f"Bearer {token(client)}"},
    )
    assert r.status_code == 404
    assert r.headers["content-type"].startswith(PROBLEM_MEDIA_TYPE)
    body = r.json()
    assert body["status"] == 404
    assert "camera-inexistante" in body["detail"]


def test_utilise_la_configuration_definie_dans_settings(client: TestClient, tmp_path: Path) -> None:
    custom = tmp_path / "cameras.yaml"
    custom.write_text(
        """
cameras:
  - id: rabat-test
    description: Caméra de test personnalisée
    stride: 2
    classes: [2, 3]
    lines:
      - id: entree
        x1: 0.1
        y1: 0.5
        x2: 0.9
        y2: 0.5
""".strip(),
        encoding="utf-8",
    )
    app.dependency_overrides[get_settings] = lambda: Settings(
        jwt_secret=SECRET,
        api_password=PASSWORD,
        load_model=False,
        cameras_config=str(custom),
    )
    r = client.get("/api/v1/cameras", headers={"Authorization": f"Bearer {token(client)}"})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0] == {
        "id": "rabat-test",
        "description": "Caméra de test personnalisée",
        "stride": 2,
        "classes": [2, 3],
        "lines": [{"id": "entree", "x1": 0.1, "y1": 0.5, "x2": 0.9, "y2": 0.5}],
    }
