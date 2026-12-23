"""Route /ready avec un vrai PostgreSQL et un vrai Redis, puis avec un Redis injoignable."""

import asyncio

import pytest
from pydantic import SecretStr
from sqlalchemy.orm import Session, sessionmaker

from traffic_agent.services.queue import ArqJobQueue
from traffic_agent.services.readiness import Readiness, check_readiness

pytestmark = pytest.mark.db


async def _check(url: str, session_factory: sessionmaker[Session]) -> Readiness:
    queue = ArqJobQueue(SecretStr(url))
    try:
        return await check_readiness(
            model_loaded=True, model_required=True, session_factory=session_factory, queue=queue
        )
    finally:
        await queue.close()


def test_pret_avec_vrais_services(session_factory: sessionmaker[Session], redis_url: str) -> None:
    result = asyncio.run(_check(redis_url, session_factory))
    assert result.ready
    assert result.checks == {"model": "ok", "database": "ok", "queue": "ok"}


def test_redis_injoignable(session_factory: sessionmaker[Session]) -> None:
    # Aucun service n'écoute sur le port 1.
    result = asyncio.run(_check("redis://127.0.0.1:1/0", session_factory))
    assert not result.ready
    assert result.checks == {"model": "ok", "database": "ok", "queue": "unavailable"}
