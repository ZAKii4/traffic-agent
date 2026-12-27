"""Envoi de vidéos et suivi des jobs par l'API, sur un vrai PostgreSQL (faux détecteur).

La file Redis est remplacée par une file qui exécute aussitôt la vraie tâche du worker : la
réponse 202 arrive une fois le job terminé, ce qui rend les tests déterministes. Le passage par
un vrai Redis et un vrai worker est vérifié dans test_queue_redis.py.
"""

import hashlib
import shutil
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.api.deps import get_job_queue, get_session_factory
from traffic_agent.api.main import app
from traffic_agent.api.rate_limit import limiter
from traffic_agent.config import CameraConfig
from traffic_agent.settings import Settings, WorkerConfig, get_settings
from traffic_agent.storage.models import CrossingEvent, Job
from traffic_agent.vision.detector import DetectorLike
from traffic_agent.vision.pipeline import count_video
from traffic_agent.worker import process_video_job

pytestmark = pytest.mark.db

PASSWORD = "mot-de-passe-de-test"
SECRET = "secret-de-test-suffisamment-long-pour-hs256"


class InlineQueue:
    """Exécute la tâche du worker dès la mise en file."""

    def __init__(self, ctx: dict[str, Any]) -> None:
        self.ctx = ctx

    async def enqueue(self, job_id: uuid.UUID, video_path: Path, camera_id: str) -> None:
        await process_video_job(self.ctx, str(job_id), str(video_path), camera_id)


class UnreachableQueue:
    async def enqueue(self, job_id: uuid.UUID, video_path: Path, camera_id: str) -> None:
        raise ConnectionError("Redis injoignable")


@pytest.fixture
def cameras_file(tmp_path: Path, test_camera: CameraConfig) -> Path:
    cameras = tmp_path / "cameras.yaml"
    cameras.write_text(yaml.safe_dump({"cameras": [test_camera.model_dump()]}), encoding="utf-8")
    return cameras


@pytest.fixture
def worker_ctx(
    cameras_file: Path, session_factory: sessionmaker[Session], moving_car_detector: DetectorLike
) -> dict[str, Any]:
    """Contexte du worker (modifiable par un test, par exemple pour un détecteur en panne)."""
    return {
        "config": WorkerConfig(cameras_config=str(cameras_file)),
        "session_factory": session_factory,
        "detector": moving_car_detector,
    }


@pytest.fixture
def api(
    tmp_path: Path,
    cameras_file: Path,
    session_factory: sessionmaker[Session],
    worker_ctx: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    cameras = cameras_file
    settings = Settings(
        jwt_secret=SECRET,
        api_password=PASSWORD,
        load_model=False,
        cameras_config=str(cameras),
        upload_dir=str(tmp_path / "uploads"),
        max_video_seconds=60,
        max_active_jobs=2,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_job_queue] = lambda: InlineQueue(worker_ctx)
    app.dependency_overrides[get_session_factory] = lambda: session_factory
    get_settings.cache_clear()
    limiter.reset()
    monkeypatch.setenv("TA_JWT_SECRET", SECRET)
    monkeypatch.setenv("TA_API_PASSWORD", PASSWORD)
    monkeypatch.setenv("TA_LOAD_MODEL", "false")
    with TestClient(app) as client:
        r = client.post("/api/v1/auth/token", data={"username": "admin", "password": PASSWORD})
        client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield client
    app.dependency_overrides.clear()
    get_settings.cache_clear()
    limiter.reset()


def upload(api: TestClient, video: Path, **form: str) -> httpx.Response:
    with video.open("rb") as f:
        return api.post(
            "/api/v1/videos",
            files={"file": (video.name, f, "video/x-msvideo")},
            data={"camera_id": "test-cam", **form},
        )


def test_envoi_202_puis_job_termine_avec_les_passages(
    api: TestClient,
    synthetic_video: Callable[..., Path],
    moving_car_detector: DetectorLike,
    test_camera: CameraConfig,
    tmp_path: Path,
) -> None:
    video = synthetic_video()
    copie = shutil.copy(video, tmp_path / "copie.avi")
    attendus = list(count_video(str(copie), test_camera, moving_car_detector))

    r = upload(api, video, recorded_at="2026-12-22T08:00:00+01:00")
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "pending"
    assert r.headers["location"] == body["status_url"] == f"/api/v1/jobs/{body['job_id']}"

    # La file de test exécute le job avant de répondre : il est déjà terminé.
    job = api.get(body["status_url"]).json()
    assert job["status"] == "done"
    assert job["error"] is None
    assert job["progress"] == {"frames_processed": 60, "frames_total": 60, "percent": 100.0}
    assert job["recorded_at"] == "2026-12-22T07:00:00Z"
    assert job["total"] == len(attendus) == 1
    assert job["totals"] == [
        {"line_id": "milieu", "direction": "in", "class_name": "car", "count": 1}
    ]
    assert list((tmp_path / "uploads").iterdir()) == []  # vidéo supprimée après traitement


def test_empreinte_de_la_video_enregistree(
    api: TestClient, synthetic_video: Callable[..., Path]
) -> None:
    video = synthetic_video()
    attendu = hashlib.sha256(video.read_bytes()).hexdigest()
    job_id = upload(api, video).json()["job_id"]
    assert api.get(f"/api/v1/jobs/{job_id}").json()["video_sha256"] == attendu


def test_deux_envois_de_la_meme_video_deux_jobs(
    api: TestClient,
    synthetic_video: Callable[..., Path],
    session_factory: sessionmaker[Session],
) -> None:
    ids = {upload(api, synthetic_video(f"v{i}.avi")).json()["job_id"] for i in range(2)}
    assert len(ids) == 2
    with session_factory() as session:
        assert session.scalar(select(func.count()).select_from(CrossingEvent)) == 2


def test_job_inconnu_404(api: TestClient) -> None:
    r = api.get(f"/api/v1/jobs/{uuid.uuid4()}")
    assert r.status_code == 404
    assert r.json()["detail"] == "Job introuvable"


def test_video_trop_longue_422(api: TestClient, synthetic_video: Callable[..., Path]) -> None:
    get_settings_override = app.dependency_overrides[get_settings]
    settings = get_settings_override().model_copy(update={"max_video_seconds": 1})
    app.dependency_overrides[get_settings] = lambda: settings
    r = upload(api, synthetic_video())  # 60 images à 25 images/s : 2,4 s
    assert r.status_code == 422
    assert "trop longue" in r.json()["detail"]
    assert list(Path(settings.upload_dir).iterdir()) == []


def test_file_pleine_503_avec_retry_after(
    api: TestClient,
    synthetic_video: Callable[..., Path],
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        session.add_all([Job(camera_id="test-cam", video_sha256="c" * 64) for _ in range(2)])
        session.commit()
    r = upload(api, synthetic_video())
    assert r.status_code == 503
    assert r.headers["retry-after"] == "30"
    settings = app.dependency_overrides[get_settings]()
    assert list(Path(settings.upload_dir).iterdir()) == []


def test_echec_du_traitement_job_failed(
    api: TestClient,
    synthetic_video: Callable[..., Path],
    broken_detector: DetectorLike,
    worker_ctx: dict[str, Any],
) -> None:
    worker_ctx["detector"] = broken_detector
    job_id = upload(api, synthetic_video()).json()["job_id"]
    job = api.get(f"/api/v1/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error"] == "RuntimeError : détecteur en panne"
    assert job["total"] == 0


def test_events_deux_envois_identiques_comptes_une_fois_par_defaut(
    api: TestClient, synthetic_video: Callable[..., Path]
) -> None:
    jobs = [upload(api, synthetic_video(f"v{i}.avi")).json()["job_id"] for i in range(2)]

    par_defaut = api.get("/api/v1/events").json()
    assert par_defaut["total"] == 1
    assert par_defaut["items"][0]["job_id"] == jobs[1]  # le traitement le plus récent
    assert api.get("/api/v1/events", params={"all_runs": "true"}).json()["total"] == 2
    assert api.get("/api/v1/events", params={"job_id": jobs[0]}).json()["total"] == 1

    item = par_defaut["items"][0]
    assert {k: item[k] for k in ("camera_id", "line_id", "direction", "class_name")} == {
        "camera_id": "test-cam",
        "line_id": "milieu",
        "direction": "in",
        "class_name": "car",
    }
    assert item["occurred_at"] is None


def test_events_periode_signale_les_passages_sans_heure(
    api: TestClient, synthetic_video: Callable[..., Path]
) -> None:
    upload(api, synthetic_video("a.avi"), recorded_at="2026-12-22T08:00:00+01:00")
    autre = synthetic_video("b.avi", frames=59)  # autre empreinte, heure inconnue
    upload(api, autre)
    r = api.get(
        "/api/v1/events",
        params={"start": "2026-12-22T07:00:00Z", "end": "2026-12-22T08:00:00Z"},
    ).json()
    assert r["total"] == 1
    assert r["excluded_without_time"] == 1
    assert r["items"][0]["occurred_at"].startswith("2026-12-22T07:00:01")


def test_file_injoignable_503_job_failed_video_supprimee(
    api: TestClient,
    synthetic_video: Callable[..., Path],
    session_factory: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    app.dependency_overrides[get_job_queue] = UnreachableQueue
    r = upload(api, synthetic_video())
    assert r.status_code == 503
    assert r.headers["retry-after"] == "30"
    assert "File de traitement indisponible" in r.json()["detail"]
    with session_factory() as session:
        job = session.scalars(select(Job)).one()
        assert (job.status, job.error) == ("failed", "File de traitement indisponible")
    assert list((tmp_path / "uploads").iterdir()) == []


class RecordingQueue:
    def __init__(self) -> None:
        self.calls: list[tuple[uuid.UUID, Path, str]] = []

    async def enqueue(self, job_id: uuid.UUID, video_path: Path, camera_id: str) -> None:
        self.calls.append((job_id, video_path, camera_id))


def test_la_video_en_file_porte_le_nom_du_job(
    api: TestClient, synthetic_video: Callable[..., Path], tmp_path: Path
) -> None:
    """Le worker peut ainsi retrouver et supprimer la vidéo d'un job interrompu."""
    queue = RecordingQueue()
    app.dependency_overrides[get_job_queue] = lambda: queue
    job_id = upload(api, synthetic_video()).json()["job_id"]
    ((queued_id, path, camera_id),) = queue.calls
    assert str(queued_id) == job_id and camera_id == "test-cam"
    assert path == tmp_path / "uploads" / f"{job_id}.avi"
    assert path.exists()


def test_liste_jobs_par_api(api: TestClient, synthetic_video: Callable[..., Path]) -> None:
    job1 = upload(api, synthetic_video("a.avi")).json()["job_id"]
    job2 = upload(api, synthetic_video("b.avi")).json()["job_id"]
    r = api.get("/api/v1/jobs", params={"camera_id": "test-cam", "status": "done", "limit": "1"})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert len(body["items"]) == 1
    assert body["items"][0]["id"] in {job1, job2}
    assert body["items"][0]["total"] == 1


def test_stats_par_api(api: TestClient, synthetic_video: Callable[..., Path]) -> None:
    upload(api, synthetic_video("a.avi"), recorded_at="2026-12-22T08:00:00+01:00")
    r = api.get("/api/v1/stats", params={"camera_id": "test-cam", "bucket": "hour"})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["by_class"] == {"car": 1}
    assert body["by_direction"] == {"in": 1}
    assert body["by_line"] == {"milieu": 1}
    assert body["by_camera"] == {"test-cam": 1}
    assert body["series"] == [{"bucket_start": "2026-12-22T07:00:00Z", "count": 1}]


def test_export_csv_par_api(api: TestClient, synthetic_video: Callable[..., Path]) -> None:
    import csv
    import io

    upload(api, synthetic_video("a.avi"), recorded_at="2026-12-22T08:00:00+01:00")
    upload(api, synthetic_video("b.avi"), recorded_at="2026-12-22T08:00:00+01:00")
    r = api.get("/api/v1/events/export", params={"camera_id": "test-cam"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert len(rows) == 1  # déduplication par défaut
    assert rows[0]["camera_id"] == "test-cam"
    assert rows[0]["class_name"] == "car"


def test_incidents_detectes_et_consultes_par_api(
    api: TestClient,
    synthetic_video: Callable[..., Path],
    cameras_file: Path,
    test_camera: CameraConfig,
) -> None:
    # Force expected_direction="out" alors que la voiture synthétique passe en "in" -> wrong_way.
    updated = test_camera.model_copy(
        update={
            "lines": [test_camera.lines[0].model_copy(update={"expected_direction": "out"})],
        }
    )
    cameras_file.write_text(yaml.safe_dump({"cameras": [updated.model_dump()]}), encoding="utf-8")

    upload(api, synthetic_video("wrong.avi"), recorded_at="2026-12-27T08:00:00+01:00")
    r = api.get("/api/v1/incidents", params={"camera_id": "test-cam", "rule_type": "wrong_way"})
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    incident_id = body["items"][0]["id"]
    assert body["items"][0]["severity"] == "high"
    assert body["items"][0]["vlm_status"] == "not_requested"

    detail = api.get(f"/api/v1/incidents/{incident_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == incident_id
    assert api.get("/api/v1/incidents/999999").status_code == 404
