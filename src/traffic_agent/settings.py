"""Paramètres de l'application, lus dans les variables d'environnement (préfixe TA_) ou .env."""

from functools import lru_cache

from limits import parse_many
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DetectorSettings(BaseSettings):
    """Paramètres du détecteur seul : utilisables en CLI, sans les secrets de l'API."""

    model_config = SettingsConfigDict(env_prefix="TA_", env_file=".env", extra="ignore")

    model_weights: str = "yolo26n.pt"
    model_imgsz: int = Field(default=1280, ge=32)
    model_conf: float = Field(default=0.25, ge=0, le=1)
    device: str | None = None  # None : choix automatique (cuda, puis mps, puis cpu)


class DatabaseSettings(BaseSettings):
    """Connexion à PostgreSQL : utilisable par l'API, Alembic et les tests, sans secret d'API."""

    model_config = SettingsConfigDict(env_prefix="TA_", env_file=".env", extra="ignore")

    # Base de développement locale (conteneur Docker sur le port 5433, voir `make db-up`).
    # SecretStr : l'URL contient le mot de passe, elle ne doit apparaître ni dans les journaux
    # ni dans un affichage des paramètres.
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://traffic:traffic-test@127.0.0.1:5433/traffic"
    )


class PrivacySettings(BaseSettings):
    """Floutage des visages et des plaques (loi 09-08), appliqué avant toute écriture d'image."""

    model_config = SettingsConfigDict(env_prefix="TA_", env_file=".env", extra="ignore")

    face_weights: str = "models/face.onnx"  # YOLO11n visages (Apache-2.0), voir `make models`
    plate_weights: str = "models/plate.onnx"  # YOLO11n plaques (AGPL-3.0), voir `make models`
    privacy_imgsz: int = Field(default=640, ge=32)
    face_conf: float = Field(default=0.25, ge=0, le=1)
    plate_conf: float = Field(default=0.15, ge=0, le=1)
    # Filet de sécurité : bas-centre flouté sur tout véhicule au moins aussi large (pixels).
    plate_fallback_min_px: int = Field(default=80, ge=0)
    # Classes COCO qui portent une plaque : voiture, moto, bus, camion (pas le vélo).
    plate_vehicle_classes: list[int] = Field(default_factory=lambda: [2, 3, 5, 7])
    box_padding: float = Field(default=0.15, ge=0)  # agrandissement des boîtes visages et plaques


class JobSettings(BaseSettings):
    """Traitement des vidéos : partagé par l'API (mise en file) et le worker (traitement)."""

    model_config = SettingsConfigDict(env_prefix="TA_", env_file=".env", extra="ignore")

    # Redis local sur le port 6380 (voir `make redis-up`), décalé comme PostgreSQL.
    redis_url: SecretStr = SecretStr("redis://127.0.0.1:6380/0")
    cameras_config: str = "configs/cameras.yaml"
    # Vidéos envoyées : stockées le temps du traitement, puis supprimées (succès ou échec).
    # Dossier commun à l'API et au worker (volume partagé dans Docker).
    upload_dir: str = "data/uploads"
    max_video_seconds: float = Field(default=600, gt=0)


class WorkerConfig(DetectorSettings, DatabaseSettings, JobSettings):
    """Paramètres du worker : sans secret d'API."""


class AgentSettings(BaseSettings):
    """Paramètres de l'Agent IA (RAG pgvector et fournisseur LLM optionnel, étape H)."""

    model_config = SettingsConfigDict(env_prefix="TA_", env_file=".env", extra="ignore")

    agent_law_corpus: str = "configs/moroccan_traffic_law.yaml"
    agent_database_url: SecretStr | None = None
    agent_llm_base_url: str | None = None
    agent_llm_api_key: SecretStr | None = None
    agent_llm_model: str = "gpt-4o-mini"
    agent_embedding_base_url: str | None = None
    agent_embedding_api_key: SecretStr | None = None
    agent_embedding_model: str = "text-embedding-3-small"
    agent_sql_timeout_ms: int = Field(default=5000, ge=500, le=30000)


class Settings(DetectorSettings, DatabaseSettings, JobSettings, AgentSettings):
    """Paramètres de l'API."""

    jwt_secret: SecretStr
    jwt_expire_minutes: int = Field(default=30, ge=1)
    api_username: str = "admin"
    api_password: SecretStr
    login_rate_limit: str = "5/minute"  # par adresse IP, ex. « 5/minute;50/hour »
    load_model: bool = True
    max_image_mb: float = Field(default=5, gt=0)
    vehicle_classes: list[int] = Field(default_factory=lambda: [1, 2, 3, 5, 7])
    max_video_mb: float = Field(default=200, gt=0)
    max_active_jobs: int = Field(default=3, ge=1)  # jobs pending ou running ; au-delà : 503

    @field_validator("jwt_secret")
    @classmethod
    def secret_assez_long(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("TA_JWT_SECRET doit faire au moins 32 caractères")
        return value

    @field_validator("login_rate_limit")
    @classmethod
    def limite_lisible(cls, value: str) -> str:
        try:
            parse_many(value)
        except ValueError as exc:
            raise ValueError(f"TA_LOGIN_RATE_LIMIT illisible : « {value} »") from exc
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
