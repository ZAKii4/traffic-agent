"""Application FastAPI : création, chargement du modèle au démarrage, routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from traffic_agent.api.errors import register_error_handlers
from traffic_agent.api.middleware import RequestContextMiddleware
from traffic_agent.api.rate_limit import limiter
from traffic_agent.api.routers import auth, count, events, videos
from traffic_agent.api.schemas import Health
from traffic_agent.logs import configure_logging
from traffic_agent.services.queue import ArqJobQueue
from traffic_agent.settings import get_settings
from traffic_agent.storage.db import build_engine, build_session_factory


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    configure_logging()
    settings = get_settings()
    app.state.detector = None
    if settings.load_model:
        from traffic_agent.vision.detector import build_detector

        app.state.detector = build_detector(settings)
    # Le moteur ne se connecte qu'à la première requête : l'API démarre même base arrêtée.
    engine = build_engine(settings.database_url)
    app.state.session_factory = build_session_factory(engine)
    app.state.job_queue = ArqJobQueue(settings.redis_url)
    yield
    await app.state.job_queue.close()
    engine.dispose()


app = FastAPI(
    title="Traffic Agent API",
    version="0.1.0",
    description="Comptage de véhicules par vision : détection, suivi et comptage par classe.",
    lifespan=lifespan,
)
app.state.limiter = limiter
app.add_middleware(RequestContextMiddleware)
register_error_handlers(app)
app.include_router(auth.router)
app.include_router(count.router)
app.include_router(videos.videos_router)
app.include_router(videos.jobs_router)
app.include_router(events.router)


@app.get("/health", response_model=Health, tags=["supervision"], summary="Le service répond")
def health(request: Request) -> Health:
    return Health(status="ok", model_loaded=request.app.state.detector is not None)
