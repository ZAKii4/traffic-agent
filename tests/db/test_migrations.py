"""Migrations Alembic : réversibles et alignées sur les modèles."""

from collections.abc import Callable

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, Engine, inspect

from traffic_agent.storage.models import Base

pytestmark = pytest.mark.db


def test_aucun_ecart_entre_les_modeles_et_les_migrations(engine: Engine) -> None:
    with engine.connect() as connection:
        contexte = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(contexte, Base.metadata) == []


def test_les_migrations_descendent_puis_remontent(
    engine: Engine, make_alembic_config: Callable[[Connection], Config]
) -> None:
    with engine.begin() as connection:
        config = make_alembic_config(connection)
        command.downgrade(config, "base")
        assert set(inspect(connection).get_table_names()) == {"alembic_version"}
        command.upgrade(config, "head")
        assert {"jobs", "crossing_events", "incidents", "law_chunks"} <= set(
            inspect(connection).get_table_names()
        )
