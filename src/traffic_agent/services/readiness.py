"""Disponibilité du service (route /ready) : modèle chargé, base et file joignables.

`/health` dit seulement que le processus répond ; `/ready` dit qu'il peut traiter une vidéo.
Docker attend `/ready` avant de déclarer l'API saine.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, Protocol

import structlog
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

# Au-delà, le composant est déclaré indisponible : la route répond vite même si un service
# ne répond plus (au lieu de bloquer le contrôle de santé de Docker).
CHECK_TIMEOUT_S = 3.0

CheckStatus = Literal["ok", "disabled", "unavailable"]

log = structlog.get_logger(__name__)


class Pingable(Protocol):
    async def ping(self) -> None: ...


@dataclass(frozen=True)
class Readiness:
    checks: dict[str, CheckStatus]

    @property
    def ready(self) -> bool:
        return "unavailable" not in self.checks.values()


def ping_database(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        session.execute(text("SELECT 1"))


async def _probe(component: str, probe: Callable[[], Awaitable[object]]) -> CheckStatus:
    try:
        await asyncio.wait_for(probe(), CHECK_TIMEOUT_S)
    except Exception as exc:
        # Seul le type d'erreur est journalisé : un message de pilote peut contenir l'URL.
        log.warning("composant_indisponible", composant=component, erreur=type(exc).__name__)
        return "unavailable"
    return "ok"


async def check_readiness(
    *,
    model_loaded: bool,
    model_required: bool,
    session_factory: sessionmaker[Session],
    queue: Pingable,
) -> Readiness:
    """Vérifie la base et la file en parallèle ; le modèle d'après l'état de l'application."""
    if model_loaded:
        model: CheckStatus = "ok"
    else:
        model = "unavailable" if model_required else "disabled"
    database, queue_status = await asyncio.gather(
        _probe("base", lambda: asyncio.to_thread(ping_database, session_factory)),
        _probe("file", queue.ping),
    )
    return Readiness(checks={"model": model, "database": database, "queue": queue_status})
