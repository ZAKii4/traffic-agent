"""Fiche de comptage manuel : passages saisis par une personne, puis vérité terrain.

Chaque passage garde son temps : deux comptages peuvent être comparés passage par passage.
"""

import re
import threading
import unicodedata
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Literal, get_args

import yaml
from pydantic import BaseModel, Field

from traffic_agent.evaluation import ClassGroup, Direction, GroundTruth

OTHER = "autre"  # triporteur, trottinette… : signalé dans les notes, hors des totaux
Vehicle = ClassGroup | Literal["autre"]


class Passage(BaseModel):
    id: int
    line_id: str
    vehicle: Vehicle
    time_s: float = Field(ge=0)
    doubtful: bool = False

    def note(self) -> str:
        what = "hors catégorie, non compté" if self.vehicle == OTHER else self.vehicle
        doubt = ", douteux" if self.doubtful else ""
        return f"{self.time_s:.1f} s, {self.line_id} : {what}{doubt}"


class CountSheet(BaseModel):
    video: str
    camera_id: str
    counted_by: str
    lines: dict[str, Direction] = Field(min_length=1)  # ligne -> sens compté
    passages: list[Passage] = []
    done: list[str] = []  # lignes entièrement comptées
    notes: str = ""

    def _check_line(self, line_id: str) -> None:
        if line_id not in self.lines:
            raise KeyError(f"ligne inconnue '{line_id}'")

    def _passage(self, passage_id: int) -> Passage:
        for passage in self.passages:
            if passage.id == passage_id:
                return passage
        raise KeyError(f"passage inconnu {passage_id}")

    def add(self, line_id: str, vehicle: Vehicle, time_s: float) -> Passage:
        self._check_line(line_id)
        next_id = max((p.id for p in self.passages), default=0) + 1
        passage = Passage(id=next_id, line_id=line_id, vehicle=vehicle, time_s=time_s)
        self.passages.append(passage)
        return passage

    def remove(self, passage_id: int) -> None:
        self.passages.remove(self._passage(passage_id))

    def toggle_doubtful(self, passage_id: int) -> None:
        passage = self._passage(passage_id)
        passage.doubtful = not passage.doubtful

    def set_done(self, line_id: str, done: bool) -> None:
        self._check_line(line_id)
        self.done = [x for x in self.lines if (done if x == line_id else x in self.done)]

    @property
    def complete(self) -> bool:
        return set(self.done) == set(self.lines)

    def to_ground_truth(self) -> GroundTruth:
        totals = Counter((p.line_id, p.vehicle) for p in self.passages)
        flagged = [p for p in self.passages if p.doubtful or p.vehicle == OTHER]
        flagged.sort(key=lambda p: p.time_s)
        return GroundTruth(
            video=self.video,
            camera_id=self.camera_id,
            counted_by=self.counted_by,
            notes="\n".join([*filter(None, [self.notes.strip()]), *(p.note() for p in flagged)]),
            counts={
                line: {direction: {g: totals[(line, g)] for g in get_args(ClassGroup)}}
                for line, direction in self.lines.items()
            },
        )


class SheetStore:
    """Enregistre la fiche à chaque modification : rien n'est perdu si la page est fermée.

    `<vidéo>_<personne>.passages.json` : tous les passages, avec leur temps.
    `<vidéo>_<personne>.yaml` : vérité terrain pour `traffic-agent evaluate`, présente
    seulement quand toutes les lignes sont déclarées terminées.
    """

    def __init__(self, sheet: CountSheet, passages_path: Path, truth_path: Path) -> None:
        self.sheet = sheet
        self.passages_path = passages_path
        self.truth_path = truth_path
        self._lock = threading.Lock()

    @classmethod
    def open(cls, folder: Path, sheet: CountSheet) -> "SheetStore":
        """Reprend la fiche existante de cette personne, ou en commence une vide."""
        stem = sheet_stem(sheet.video, sheet.counted_by)
        passages_path, truth_path = folder / f"{stem}.passages.json", folder / f"{stem}.yaml"
        if passages_path.exists():
            saved = CountSheet.model_validate_json(passages_path.read_text(encoding="utf-8"))
            if (saved.camera_id, saved.lines) != (sheet.camera_id, sheet.lines):
                raise ValueError(f"{passages_path} a été commencé avec une autre configuration")
            sheet = saved
        elif truth_path.exists():
            raise FileExistsError(f"{truth_path} existe déjà et ne vient pas de cet outil")
        folder.mkdir(parents=True, exist_ok=True)
        return cls(sheet, passages_path, truth_path)

    @contextmanager
    def edit(self) -> Iterator[CountSheet]:
        """Modifie une copie, l'enregistre, puis l'adopte : une erreur ne change rien."""
        with self._lock:
            draft = self.sheet.model_copy(deep=True)
            yield draft
            write_atomic(self.passages_path, draft.model_dump_json(indent=2))
            if draft.complete:
                truth = draft.to_ground_truth().model_dump()
                write_atomic(
                    self.truth_path, yaml.safe_dump(truth, allow_unicode=True, sort_keys=False)
                )
            else:
                self.truth_path.unlink(missing_ok=True)
            self.sheet = draft


def sheet_stem(video: str, counted_by: str) -> str:
    """Début du nom des fichiers d'une personne pour une vidéo."""
    return f"{Path(video).stem}_{slug(counted_by)}"


def slug(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")
    if not slug:
        raise ValueError(f"nom de personne inutilisable : '{name}'")
    return slug


def write_atomic(path: Path, text: str) -> None:
    """Écrit à côté puis remplace : jamais de fichier à moitié écrit."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
