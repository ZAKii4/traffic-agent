"""Fixtures des tests de base : PostgreSQL réel, désigné par TA_TEST_DATABASE_URL.

Sans cette variable, les tests sont sautés ; avec TA_REQUIRE_DB=1 (CI), ils échouent, pour qu'un
test de base ne soit jamais ignoré sans que cela se voie.
"""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.orm import Session

from traffic_agent.storage.models import Base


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


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    engine = create_engine(_test_database_url())
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """Session dans une transaction annulée à la fin : chaque test part d'une base vide."""
    with engine.connect() as connection:
        transaction = connection.begin()
        with Session(bind=connection, join_transaction_mode="create_savepoint") as session:
            yield session
        transaction.rollback()
