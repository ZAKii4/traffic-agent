"""Format d'erreur RFC 9457, X-Request-ID, journaux JSON et limite sur la connexion."""

import io
import json
import logging

import pytest
from conftest import PASSWORD, SECRET, png_bytes, token
from fastapi.testclient import TestClient

from traffic_agent.api.deps import get_detector
from traffic_agent.api.main import app
from traffic_agent.settings import Settings, get_settings

LOGIN = "/api/v1/auth/token"
IMAGE = "/api/v1/count/image"
PROBLEM = "application/problem+json"


def assert_problem(response, status: int) -> dict:
    assert response.status_code == status
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert {"type", "title", "status", "detail", "request_id"} <= body.keys()
    assert body["type"] == "about:blank"
    assert body["status"] == status
    assert body["request_id"] == response.headers["x-request-id"]
    return body


def auth(client: TestClient) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(client)}"}


def test_sans_jeton(client: TestClient) -> None:
    r = client.post(IMAGE, files={"file": ("a.png", png_bytes(), "image/png")})
    assert assert_problem(r, 401)["detail"] == "Authentification requise"
    assert r.headers["www-authenticate"] == "Bearer"


def test_mauvais_mot_de_passe(client: TestClient) -> None:
    r = client.post(LOGIN, data={"username": "admin", "password": "faux"})
    assert assert_problem(r, 401)["detail"] == "Identifiants incorrects"


def test_route_inconnue_et_methode_interdite(client: TestClient) -> None:
    assert assert_problem(client.get("/nulle-part"), 404)["detail"] == "Ressource introuvable"
    r = client.delete("/health")
    assert assert_problem(r, 405)["detail"] == "Méthode non autorisée"
    assert r.headers["allow"] == "GET"


def test_erreur_metier(client: TestClient) -> None:
    r = client.post(
        IMAGE, files={"file": ("a.pdf", b"%PDF", "application/pdf")}, headers=auth(client)
    )
    assert assert_problem(r, 415)["detail"] == "Formats acceptés : JPEG, PNG"


def test_validation_sans_recopier_les_valeurs_recues(client: TestClient) -> None:
    r = client.post(LOGIN, data={"password": "valeur-confidentielle"})
    body = assert_problem(r, 422)
    assert [e["field"] for e in body["errors"]] == ["body.username"]
    assert "valeur-confidentielle" not in r.text


class DetecteurEnPanne:
    names = {2: "car"}

    def detect(self, frame: object) -> None:
        raise RuntimeError("détail interne /chemin/secret")


def test_erreur_imprevue_sans_fuite(client: TestClient) -> None:
    app.dependency_overrides[get_detector] = DetecteurEnPanne
    r = client.post(
        IMAGE, files={"file": ("a.png", png_bytes(), "image/png")}, headers=auth(client)
    )
    assert assert_problem(r, 500)["detail"] == "Erreur interne du serveur"
    assert "secret" not in r.text


def test_request_id_genere(client: TestClient) -> None:
    first = client.get("/health").headers["x-request-id"]
    second = client.get("/health").headers["x-request-id"]
    assert len(first) == 32 and first != second


def test_request_id_valide_repris(client: TestClient) -> None:
    r = client.get("/health", headers={"X-Request-ID": "abc-123.test_ID"})
    assert r.headers["x-request-id"] == "abc-123.test_ID"


@pytest.mark.parametrize("value", ["x" * 65, "avec espace", 'a"}{', ""])
def test_request_id_invalide_remplace(client: TestClient, value: str) -> None:
    r = client.get("/health", headers={"X-Request-ID": value})
    assert r.headers["x-request-id"] != value
    assert len(r.headers["x-request-id"]) == 32


def captured_logs() -> io.StringIO:
    """Redirige la sortie du gestionnaire JSON installé au démarrage de l'application."""
    handler = logging.getLogger("traffic_agent").handlers[0]
    assert isinstance(handler, logging.StreamHandler)
    stream = io.StringIO()
    handler.setStream(stream)
    return stream


def test_journal_json_sans_secret_ni_parametres_d_url(client: TestClient) -> None:
    stream = captured_logs()
    client.post(
        f"{LOGIN}?note=valeur-url",
        data={"username": "admin", "password": PASSWORD},
        headers={"X-Request-ID": "trace-42"},
    )
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    (entry,) = [line for line in lines if line["event"] == "requete_http"]
    assert entry["request_id"] == "trace-42"
    assert (entry["method"], entry["path"], entry["status"]) == ("POST", LOGIN, 200)
    assert entry["duration_ms"] >= 0 and entry["level"] == "info" and entry["timestamp"]
    for secret in (PASSWORD, "valeur-url", "eyJ"):
        assert secret not in stream.getvalue()


def test_journal_d_une_erreur_imprevue(client: TestClient) -> None:
    app.dependency_overrides[get_detector] = DetecteurEnPanne
    headers = {**auth(client), "X-Request-ID": "panne-1"}
    stream = captured_logs()
    client.post(IMAGE, files={"file": ("a.png", png_bytes(), "image/png")}, headers=headers)
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    (error,) = [line for line in lines if line["event"] == "erreur_non_geree"]
    assert error["request_id"] == "panne-1"
    assert "RuntimeError" in error["exception"]


def test_limite_sur_la_connexion(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TA_LOGIN_RATE_LIMIT", "3/minute")
    get_settings.cache_clear()
    for _ in range(3):
        r = client.post(LOGIN, data={"username": "admin", "password": "faux"})
        assert r.status_code == 401
    # Même le bon mot de passe est refusé une fois la limite atteinte.
    r = client.post(LOGIN, data={"username": "admin", "password": PASSWORD})
    assert_problem(r, 429)
    assert 1 <= int(r.headers["retry-after"]) <= 61
    assert client.get("/health").status_code == 200


def test_limite_par_defaut_de_cinq_par_minute(client: TestClient) -> None:
    statuses = [
        client.post(LOGIN, data={"username": "admin", "password": "faux"}).status_code
        for _ in range(6)
    ]
    assert statuses == [401] * 5 + [429]


@pytest.mark.parametrize("value", ["", "beaucoup", "5/siecle"])
def test_limite_mal_ecrite_refusee_au_demarrage(value: str) -> None:
    with pytest.raises(ValueError, match="TA_LOGIN_RATE_LIMIT"):
        Settings(jwt_secret=SECRET, api_password=PASSWORD, login_rate_limit=value)


def test_les_erreurs_sont_documentees(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for path, codes in ((LOGIN, ("401", "422", "429")), (IMAGE, ("401", "413", "415", "422"))):
        responses = paths[path]["post"]["responses"]
        for code in codes:
            schema = responses[code]["content"][PROBLEM]["schema"]
            assert "detail" in schema["properties"]


def test_sans_jeton_et_sans_modele_repond_401_et_non_503(client: TestClient) -> None:
    """L'authentification passe avant tout : l'état du service ne fuit pas aux anonymes."""
    del app.dependency_overrides[get_detector]
    files = {"file": ("a.png", png_bytes(), "image/png")}
    assert_problem(client.post(IMAGE, files=files), 401)
    r = client.post(IMAGE, files=files, headers=auth(client))
    assert assert_problem(r, 503)["detail"] == "Modèle non chargé"
