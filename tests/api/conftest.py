"""Éléments communs aux tests d'API : faux détecteur, paramètres de test et client."""

from collections.abc import Iterator

import cv2
import numpy as np
import pytest
import supervision as sv
from fastapi.testclient import TestClient

from traffic_agent.api.deps import get_detector
from traffic_agent.api.main import app
from traffic_agent.api.rate_limit import limiter
from traffic_agent.settings import Settings, get_settings

PASSWORD = "mot-de-passe-de-test"
SECRET = "secret-de-test-suffisamment-long-pour-hs256"


class FakeDetector:
    names = {2: "car", 7: "truck", 0: "person"}

    def detect(self, frame: np.ndarray) -> sv.Detections:
        return sv.Detections(
            xyxy=np.array([[10, 20, 110, 90], [200, 40, 380, 210], [5, 5, 15, 30]], dtype=float),
            confidence=np.array([0.91, 0.84, 0.77]),
            class_id=np.array([2, 7, 0]),
        )


def make_settings() -> Settings:
    return Settings(jwt_secret=SECRET, api_password=PASSWORD, load_model=False)


def png_bytes() -> bytes:
    ok, buf = cv2.imencode(".png", np.zeros((64, 64, 3), dtype=np.uint8))
    assert ok
    return buf.tobytes()


def token(client: TestClient, password: str = PASSWORD) -> str:
    r = client.post("/api/v1/auth/token", data={"username": "admin", "password": password})
    assert r.status_code == 200
    return str(r.json()["access_token"])


@pytest.fixture
def client() -> Iterator[TestClient]:
    app.dependency_overrides[get_settings] = make_settings
    app.dependency_overrides[get_detector] = FakeDetector
    get_settings.cache_clear()
    limiter.reset()
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TA_JWT_SECRET", SECRET)
        mp.setenv("TA_API_PASSWORD", PASSWORD)
        mp.setenv("TA_LOAD_MODEL", "false")
        mp.delenv("TA_LOGIN_RATE_LIMIT", raising=False)
        with TestClient(app) as c:
            yield c
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    limiter.reset()
