"""Fixtures des tests de base : PostgreSQL réel, désigné par TA_TEST_DATABASE_URL.

Sans cette variable, les tests sont sautés ; avec TA_REQUIRE_DB=1 (CI), ils échouent, pour qu'un
test de base ne soit jamais ignoré sans que cela se voie.

Le schéma est créé par les migrations Alembic (pas par create_all) : chaque test vérifie aussi
que les migrations produisent le schéma attendu.
"""

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import cv2
import numpy as np
import pytest
import supervision as sv
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.config import CameraConfig

ALEMBIC_INI = Path(__file__).parents[2] / "alembic.ini"


def _test_database_url() -> str:
    url = os.environ.get("TA_TEST_DATABASE_URL")
    if not url:
        message = "TA_TEST_DATABASE_URL absent : tests de base non exécutés (voir make test-db)"
        if os.environ.get("TA_REQUIRE_DB") == "1":
            pytest.fail(f"TA_REQUIRE_DB=1 mais {message}")
        pytest.skip(message)
    database = make_url(url).database or ""
    if "test" not in database:
        pytest.fail(
            f"Base « {database} » refusée : les tests la vident, son nom doit contenir « test »"
        )
    return url


def alembic_config(connection: Connection) -> Config:
    """Configuration Alembic qui réutilise la connexion du test (aucune URL dans alembic.ini)."""
    config = Config(str(ALEMBIC_INI))
    config.attributes["connection"] = connection
    config.attributes["configure_logger"] = False
    return config


def reset_schema(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    engine = create_engine(_test_database_url())
    reset_schema(engine)
    with engine.begin() as connection:
        command.upgrade(alembic_config(connection), "head")
    yield engine
    reset_schema(engine)
    engine.dispose()


@pytest.fixture
def make_alembic_config() -> Callable[[Connection], Config]:
    return alembic_config


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """Session dans une transaction annulée à la fin : chaque test part d'une base vide."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()


@pytest.fixture
def session_factory(engine: Engine) -> Iterator[sessionmaker[Session]]:
    """Sessions qui valident vraiment (tâches de fond, API) ; tables vidées après le test."""
    yield sessionmaker(engine, expire_on_commit=False)
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE jobs, law_chunks CASCADE"))


# --- Vidéo synthétique et faux détecteur : une voiture qui descend et franchit une ligne ---

VIDEO_SIZE = (320, 240)
VIDEO_FPS = 25.0
BRIGHTNESS_STEP = 4  # luminosité de l'image i = 4 i : le faux détecteur en déduit i


class MovingCarDetector:
    """Place une voiture d'après la luminosité de l'image : aucun état, résultat reproductible."""

    names = {2: "car"}

    def detect(self, frame: np.ndarray) -> sv.Detections:
        i = round(float(frame.mean()) / BRIGHTNESS_STEP)
        return sv.Detections(
            xyxy=np.array([[140, 10 + 3 * i, 180, 40 + 3 * i]], dtype=float),
            confidence=np.array([0.9]),
            class_id=np.array([2]),
        )


class BrokenDetector:
    names = {2: "car"}

    def detect(self, frame: np.ndarray) -> sv.Detections:
        raise RuntimeError("détecteur en panne")


def write_synthetic_video(path: Path, frames: int = 60) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), VIDEO_FPS, VIDEO_SIZE)
    for i in range(frames):
        writer.write(np.full((VIDEO_SIZE[1], VIDEO_SIZE[0], 3), BRIGHTNESS_STEP * i, np.uint8))
    writer.release()
    return path


@pytest.fixture
def synthetic_video(tmp_path: Path) -> Callable[..., Path]:
    """Fabrique : synthetic_video(nom, frames=60) écrit une vidéo dans un dossier temporaire."""

    def make(name: str = "voiture.avi", frames: int = 60) -> Path:
        return write_synthetic_video(tmp_path / name, frames)

    return make


@pytest.fixture
def moving_car_detector() -> MovingCarDetector:
    return MovingCarDetector()


@pytest.fixture
def broken_detector() -> BrokenDetector:
    return BrokenDetector()


@pytest.fixture
def test_camera() -> CameraConfig:
    return CameraConfig.model_validate(
        {
            "id": "test-cam",
            "classes": [2],
            "lines": [{"id": "milieu", "x1": 0, "y1": 0.5, "x2": 1, "y2": 0.5}],
        }
    )


@pytest.fixture
def redis_url() -> Iterator[str]:
    """Redis de test (TA_TEST_REDIS_URL), vidé avant et après ; mêmes règles que la base."""
    import redis

    url = os.environ.get("TA_TEST_REDIS_URL")
    if not url:
        message = "TA_TEST_REDIS_URL absent : tests Redis non exécutés (voir make test-db)"
        if os.environ.get("TA_REQUIRE_DB") == "1":
            pytest.fail(f"TA_REQUIRE_DB=1 mais {message}")
        pytest.skip(message)
    client = redis.Redis.from_url(url)
    client.flushdb()
    yield url
    client.flushdb()
    client.close()
