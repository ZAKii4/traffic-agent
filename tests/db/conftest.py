"""Fixtures des tests de base : PostgreSQL réel, désigné par TA_TEST_DATABASE_URL.

Sans cette variable, les tests sont sautés ; avec TA_REQUIRE_DB=1 (CI), ils échouent, pour qu'un
test de base ne soit jamais ignoré sans que cela se voie.

Le schéma est créé par les migrations Alembic (pas par create_all) : chaque test vérifie aussi
que les migrations produisent le schéma attendu.
"""

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, make_url, text
from sqlalchemy.orm import Session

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
