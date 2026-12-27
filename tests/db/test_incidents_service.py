"""Persistance et filtrage des incidents sur un vrai PostgreSQL."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.config import CameraConfig, LineConfig, RulesConfig
from traffic_agent.services.incidents import IncidentFilters, get_incident, list_incidents
from traffic_agent.services.jobs import create_job, process_job
from traffic_agent.storage.models import Incident, Job
from traffic_agent.vision.detector import DetectorLike

pytestmark = pytest.mark.db

T0 = datetime(2026, 12, 27, 8, 0, tzinfo=UTC)


def test_process_job_enregistre_les_incidents_detectes(
    session_factory: sessionmaker[Session],
    synthetic_video: Callable[..., Path],
    moving_car_detector: DetectorLike,
) -> None:
    # La voiture synthétique franchit la ligne en sens « in » : on impose « out » -> contre-sens.
    camera = CameraConfig(
        id="cam-regles",
        classes=[2],
        lines=[LineConfig(id="milieu", x1=0, y1=0.5, x2=1, y2=0.5, expected_direction="out")],
        rules=RulesConfig(congestion_window_s=10.0, congestion_threshold=1),
    )
    with session_factory() as session:
        job_id = create_job(session, camera.id, "d" * 64, T0, max_active=5).id

    process_job(job_id, synthetic_video(), camera, moving_car_detector, session_factory)

    with session_factory() as session:
        page = list_incidents(session, IncidentFilters(camera_id="cam-regles"))
    assert page.total == 2
    assert {inc.rule_type for inc in page.items} == {"wrong_way", "congestion"}
    wrong_way = next(inc for inc in page.items if inc.rule_type == "wrong_way")
    assert wrong_way.severity == "high"
    assert wrong_way.vlm_status == "not_requested"
    assert wrong_way.occurred_at is not None


def test_list_incidents_deduplication_filtres_et_get(
    session_factory: sessionmaker[Session],
) -> None:
    with session_factory() as session:
        ancien = Job(
            camera_id="cam-a",
            video_sha256="e" * 64,
            status="done",
            finished_at=T0,
            recorded_at=T0,
        )
        ancien.incidents = [
            Incident(
                camera_id="cam-a",
                rule_type="wrong_way",
                severity="high",
                video_time_s=1.0,
                occurred_at=T0 + timedelta(seconds=1),
                summary="Ancien contre-sens",
                details={"tracker_id": 1},
            )
        ]
        recent = Job(
            camera_id="cam-a",
            video_sha256="e" * 64,
            status="done",
            finished_at=T0 + timedelta(hours=1),
            recorded_at=T0,
        )
        recent.incidents = [
            Incident(
                camera_id="cam-a",
                rule_type="congestion",
                severity="medium",
                video_time_s=5.0,
                occurred_at=T0 + timedelta(seconds=5),
                summary="Congestion",
                details={"count": 15},
            ),
            Incident(
                camera_id="cam-a",
                rule_type="camera_silence",
                severity="low",
                video_time_s=0.0,
                occurred_at=None,
                summary="Silence",
                details={},
            ),
        ]
        session.add_all([ancien, recent])
        session.commit()
        recent_id = recent.incidents[0].id

    with session_factory() as session:
        page = list_incidents(session, IncidentFilters())
        assert page.total == 2  # ancien job ignoré par défaut
        assert list_incidents(session, IncidentFilters(all_runs=True)).total == 3
        assert list_incidents(session, IncidentFilters(severity="medium")).total == 1
        periode = list_incidents(session, IncidentFilters(start=T0, end=T0 + timedelta(minutes=1)))
        assert periode.total == 1
        assert periode.excluded_without_time == 1
        found = get_incident(session, recent_id)
        assert found is not None and found.summary == "Congestion"
        assert get_incident(session, 999999) is None
