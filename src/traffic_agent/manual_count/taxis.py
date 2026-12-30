"""Marquage des taxis après le comptage : chaque « voiture » de la fiche est revue une par une.

La fiche de comptage n'est jamais modifiée : les réponses vont dans `<vidéo>_<personne>.taxis.json`,
et une copie de la fiche est gardée dans `origine/`. Seule la fiche de la personne demandée est
lue : personne ne voit les réponses d'un autre. Aucune prédiction n'est affichée.
"""

import shutil
import threading
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from traffic_agent.config import LineConfig
from traffic_agent.manual_count.server import local_app
from traffic_agent.manual_count.sheet import CountSheet, Passage, sheet_stem, write_atomic

PAGE = Path(__file__).with_name("taxis.html")
CAR = "voiture"
Mark = Literal["taxi", "voiture", "douteux"]


class TaxiSheet(BaseModel):
    video: str
    counted_by: str
    marks: dict[int, Mark] = {}  # identifiant du passage -> réponse
    times: dict[int, float] = {}  # temps du passage au moment de la réponse


class NewMark(BaseModel):
    mark: Mark


class TaxiStore:
    def __init__(self, count: CountSheet, saved: TaxiSheet, path: Path) -> None:
        self.count = count
        self.path = path
        self.cars: list[Passage] = sorted(
            (p for p in count.passages if p.vehicle == CAR), key=lambda p: (p.line_id, p.time_s)
        )
        # Fiche corrigée depuis la réponse : celle-ci ne vaut plus pour ce passage.
        times = {p.id: p.time_s for p in self.cars}
        valid = {i: m for i, m in saved.marks.items() if saved.times.get(i) == times.get(i)}
        self._saved = saved.model_copy(update={"marks": valid})
        self._lock = threading.Lock()

    @classmethod
    def open(cls, folder: Path, video: str, counted_by: str) -> "TaxiStore":
        stem = sheet_stem(video, counted_by)
        source = folder / f"{stem}.passages.json"
        if not source.exists():
            raise FileNotFoundError(f"{source} absent : comptez d'abord avec `manual-count`")
        count = CountSheet.model_validate_json(source.read_text(encoding="utf-8"))
        if not count.complete:
            raise ValueError(f"{source} : comptage non terminé, finissez toutes les lignes d'abord")
        originals = folder / "origine"
        originals.mkdir(exist_ok=True)
        for file in (source, folder / f"{stem}.yaml"):
            if file.exists() and not (originals / file.name).exists():
                shutil.copy2(file, originals / file.name)
        path = folder / f"{stem}.taxis.json"
        saved = (
            TaxiSheet.model_validate_json(path.read_text(encoding="utf-8"))
            if path.exists()
            else TaxiSheet(video=count.video, counted_by=count.counted_by)
        )
        return cls(count, saved, path)

    @property
    def marks(self) -> dict[int, Mark]:
        return self._saved.marks

    def mark(self, passage_id: int, mark: Mark) -> None:
        with self._lock:
            time_s = next((p.time_s for p in self.cars if p.id == passage_id), None)
            if time_s is None:
                raise KeyError(f"passage {passage_id} : pas une voiture de cette fiche")
            draft = self._saved.model_copy(deep=True)
            draft.marks[passage_id] = mark
            draft.times[passage_id] = time_s
            write_atomic(self.path, draft.model_dump_json(indent=2))
            self._saved = draft


def create_taxi_app(
    store: TaxiStore, video: Path, fps: float, geometry: list[LineConfig]
) -> FastAPI:
    app = local_app("Marquage des taxis", PAGE, video)

    def state() -> dict[str, Any]:
        return {
            "video": store.count.video,
            "counted_by": store.count.counted_by,
            "fps": fps,
            "geometry": {line.id: line.model_dump() for line in geometry},
            "cars": [p.model_dump() for p in store.cars],
            "passages": [p.model_dump() for p in store.count.passages],
            "marks": store.marks,
            "file": str(store.path),
        }

    @app.get("/api/state")
    def read_state() -> dict[str, Any]:
        return state()

    @app.put("/api/marks/{passage_id}")
    def set_mark(passage_id: int, body: NewMark) -> dict[str, Any]:
        try:
            store.mark(passage_id, body.mark)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        return state()

    return app
