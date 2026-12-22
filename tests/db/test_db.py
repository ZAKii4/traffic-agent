"""Moteur et sessions construits à partir de l'URL secrète."""

import os

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, text

from traffic_agent.storage.db import build_engine, build_session_factory
from traffic_agent.storage.models import Job

pytestmark = pytest.mark.db


def test_le_moteur_se_connecte_et_les_objets_restent_lisibles_apres_commit(engine: Engine) -> None:
    moteur = build_engine(SecretStr(os.environ["TA_TEST_DATABASE_URL"]))
    try:
        with moteur.connect() as connexion:
            assert connexion.execute(text("select 1")).scalar_one() == 1
        with build_session_factory(moteur)() as session:
            job = Job(camera_id="demo-autoroute", video_sha256="b" * 64)
            session.add(job)
            session.commit()
            assert job.status == "pending"  # pas de rechargement après commit
            session.delete(job)
            session.commit()
    finally:
        moteur.dispose()


def test_le_mot_de_passe_n_apparait_pas_dans_le_moteur() -> None:
    moteur = build_engine(SecretStr("postgresql+psycopg://u:motdepasse@127.0.0.1:1/base_test"))
    assert "motdepasse" not in repr(moteur)
    moteur.dispose()
