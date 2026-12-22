"""Connexion à PostgreSQL : moteur et fabrique de sessions (SQLAlchemy 2, synchrone)."""

from pydantic import SecretStr
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


def build_engine(database_url: SecretStr) -> Engine:
    """Moteur partagé par l'application ; pool_pre_ping écarte les connexions coupées."""
    return create_engine(database_url.get_secret_value(), pool_pre_ping=True)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """expire_on_commit=False : les objets restent lisibles après le commit (réponses d'API)."""
    return sessionmaker(engine, expire_on_commit=False)
