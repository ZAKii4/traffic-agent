"""Limite de débit. Seul module à instancier slowapi, pour pouvoir le remplacer."""

from slowapi import Limiter
from slowapi.util import get_remote_address

from traffic_agent.settings import get_settings

# Compteurs en mémoire : propres à un processus et remis à zéro au redémarrage.
limiter = Limiter(key_func=get_remote_address)


def login_limit() -> str:
    return get_settings().login_rate_limit
