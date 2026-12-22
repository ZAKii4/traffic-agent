"""Réglages du worker arq, sans Redis."""

from pydantic import SecretStr

from traffic_agent.services.queue import PROCESS_VIDEO_JOB, deserialize, redis_settings, serialize
from traffic_agent.worker import WorkerSettings


def test_messages_en_json_aller_retour() -> None:
    message = {"f": PROCESS_VIDEO_JOB, "a": ["id", "/chemin.mp4", "cam"], "k": {}}
    assert (
        serialize(message)
        == b'{"f": "process_video_job", "a": ["id", "/chemin.mp4", "cam"], "k": {}}'
    )
    assert deserialize(serialize(message)) == message


def test_un_traitement_a_la_fois_sans_relance() -> None:
    assert WorkerSettings.max_jobs == 1
    (fonction,) = WorkerSettings.functions
    assert (fonction.name, fonction.max_tries) == (PROCESS_VIDEO_JOB, 1)
    assert WorkerSettings.job_serializer is serialize


def test_adresse_redis_lue() -> None:
    settings = redis_settings(SecretStr("redis://example:6390/3"))
    assert (settings.host, settings.port, settings.database) == ("example", 6390, 3)
