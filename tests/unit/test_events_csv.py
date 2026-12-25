"""Sérialisation CSV des passages (sans base de données)."""

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta, timezone

from traffic_agent.services.events import CSV_COLUMNS, EventRow, format_events_csv
from traffic_agent.storage.models import CrossingEvent


def test_csv_vide_contient_uniquement_l_entete() -> None:
    contenu = format_events_csv([])
    lignes = list(csv.reader(io.StringIO(contenu)))
    assert lignes == [list(CSV_COLUMNS)]


def test_csv_formate_les_passages_et_horodatages_utc() -> None:
    job_id = uuid.uuid4()
    casablanca = timezone(timedelta(hours=1))
    rows = [
        EventRow(
            event=CrossingEvent(
                id=1,
                job_id=job_id,
                line_id="vers_camera",
                direction="in",
                tracker_id=7,
                class_name="car",
                video_time_s=2.5,
                occurred_at=datetime(2026, 12, 22, 8, 0, 2, tzinfo=casablanca),
            ),
            camera_id="demo-autoroute",
        ),
        EventRow(
            event=CrossingEvent(
                id=2,
                job_id=job_id,
                line_id="s_eloigne",
                direction="out",
                tracker_id=9,
                class_name="truck",
                video_time_s=4.0,
                occurred_at=None,
            ),
            camera_id="demo-autoroute",
        ),
    ]
    parsed = list(csv.DictReader(io.StringIO(format_events_csv(rows))))
    assert len(parsed) == 2
    assert parsed[0] == {
        "id": "1",
        "job_id": str(job_id),
        "camera_id": "demo-autoroute",
        "line_id": "vers_camera",
        "direction": "in",
        "tracker_id": "7",
        "class_name": "car",
        "video_time_s": "2.5",
        "occurred_at": datetime(2026, 12, 22, 7, 0, 2, tzinfo=UTC)
        .isoformat()
        .replace("+00:00", "Z"),
    }
    assert parsed[1]["occurred_at"] == ""
    assert parsed[1]["class_name"] == "truck"
