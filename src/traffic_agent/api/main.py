"""Application FastAPI : création, chargement du modèle au démarrage, routes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from traffic_agent.api.deps import JobQueueDep, SessionFactoryDep, SettingsDep
from traffic_agent.api.errors import register_error_handlers
from traffic_agent.api.middleware import RequestContextMiddleware
from traffic_agent.api.rate_limit import limiter
from traffic_agent.api.routers import agent, auth, cameras, count, events, incidents, stats, videos
from traffic_agent.api.schemas import Health, ReadyOut
from traffic_agent.logs import configure_logging
from traffic_agent.services.queue import ArqJobQueue
from traffic_agent.services.readiness import check_readiness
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
app.include_router(agent.router)
app.include_router(auth.router)
app.include_router(cameras.router)
app.include_router(count.router)
app.include_router(videos.videos_router)
app.include_router(videos.jobs_router)
app.include_router(events.router)
app.include_router(incidents.router)
app.include_router(stats.router)

STATIC_DIR = Path(__file__).resolve().parent.parent / "ui" / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def web_index() -> FileResponse:
    """Sert l'interface web moderne (HTML/CSS/JS) à la racine de l'API."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health", response_model=Health, tags=["supervision"], summary="Le service répond")
def health(request: Request) -> Health:
    return Health(status="ok", model_loaded=request.app.state.detector is not None)


@app.get(
    "/ready",
    response_model=ReadyOut,
    responses={503: {"model": ReadyOut, "description": "Un composant ne répond pas"}},
    tags=["supervision"],
    summary="Prêt à traiter : modèle chargé, base et file joignables",
)
async def ready(
    request: Request,
    response: Response,
    settings: SettingsDep,
    session_factory: SessionFactoryDep,
    queue: JobQueueDep,
) -> ReadyOut:
    result = await check_readiness(
        model_loaded=request.app.state.detector is not None,
        model_required=settings.load_model,
        session_factory=session_factory,
        queue=queue,
    )
    if not result.ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyOut(status="ready" if result.ready else "not_ready", checks=result.checks)
