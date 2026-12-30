"""Page locale de comptage : la vidéo de relecture, le clavier, et l'enregistrement.

Servie sur 127.0.0.1 seulement : la vidéo est une donnée personnelle.
"""

from pathlib import Path
from typing import Any

import cv2
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from traffic_agent.config import LineConfig
from traffic_agent.manual_count.sheet import SheetStore, Vehicle

PAGE = Path(__file__).with_name("page.html")


class NewPassage(BaseModel):
    line_id: str
    vehicle: Vehicle
    time_s: float = Field(ge=0)


class LineDone(BaseModel):
    done: bool


class Notes(BaseModel):
    notes: str


def video_fps(video: Path) -> float:
    capture = cv2.VideoCapture(str(video))
    try:
        if not capture.isOpened():
            raise ValueError(f"vidéo illisible : {video}")
        return float(capture.get(cv2.CAP_PROP_FPS)) or 25.0
    finally:
        capture.release()


def local_app(title: str, page: Path, video: Path) -> FastAPI:
    """Application locale : une page et la vidéo, lisible par morceaux."""
    app = FastAPI(title=title, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/")
    def page_file() -> FileResponse:
        return FileResponse(page, media_type="text/html", headers={"Cache-Control": "no-store"})

    @app.get("/video")
    def video_file() -> FileResponse:
        return FileResponse(video, media_type="video/mp4")

    return app


def create_app(store: SheetStore, video: Path, fps: float, geometry: list[LineConfig]) -> FastAPI:
    app = local_app("Comptage manuel", PAGE, video)

    def state() -> dict[str, Any]:
        return {
            "sheet": store.sheet.model_dump(),
            "geometry": [line.model_dump() for line in geometry],
            "fps": fps,
            "truth_file": str(store.truth_path) if store.sheet.complete else None,
        }

    @app.get("/api/state")
    def read_state() -> dict[str, Any]:
        return state()

    @app.post("/api/passages")
    def add_passage(body: NewPassage) -> dict[str, Any]:
        try:
            with store.edit() as sheet:
                sheet.add(body.line_id, body.vehicle, body.time_s)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return state()

    @app.post("/api/passages/{passage_id}/doubtful")
    def toggle_doubtful(passage_id: int) -> dict[str, Any]:
        try:
            with store.edit() as sheet:
                sheet.toggle_doubtful(passage_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return state()

    @app.delete("/api/passages/{passage_id}")
    def remove_passage(passage_id: int) -> dict[str, Any]:
        try:
            with store.edit() as sheet:
                sheet.remove(passage_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return state()

    @app.put("/api/lines/{line_id}/done")
    def set_line_done(line_id: str, body: LineDone) -> dict[str, Any]:
        try:
            with store.edit() as sheet:
                sheet.set_done(line_id, body.done)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return state()

    @app.put("/api/notes")
    def set_notes(body: Notes) -> dict[str, Any]:
        with store.edit() as sheet:
            sheet.notes = body.notes
        return state()

    return app
