"""Évaluation du comptage : passages comptés comparés à une vérité terrain humaine.

La vérité terrain (YAML) donne, pour chaque ligne et chaque sens, le nombre de véhicules par
groupe de classes, compté à la main sur la vidéo de relecture (lignes tracées, même position
que la configuration). Elle n'a de sens que pour ces lignes-là : déplacer une ligne impose de
recompter.

Groupes de classes : les classes COCO détectées sont regroupées comme un humain les distingue
de nuit (bus et camion se confondent, une camionnette est une « voiture »).
"""

import json
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, NonNegativeInt

from traffic_agent.vision.counter import CrossingEvent

ClassGroup = Literal["voiture", "moto", "poids_lourd", "velo"]
Direction = Literal["in", "out"]

CLASS_GROUPS: dict[str, str] = {
    "car": "voiture",
    "motorcycle": "moto",
    "bus": "poids_lourd",
    "truck": "poids_lourd",
    "bicycle": "velo",
}
OTHER_GROUP = "autre"  # classe détectée hors des groupes (ne devrait pas arriver)


class GroundTruth(BaseModel):
    video: str
    camera_id: str
    counted_by: str = ""
    notes: str = ""
    # ligne -> sens -> groupe de classes -> nombre de véhicules
    counts: dict[str, dict[Direction, dict[ClassGroup, NonNegativeInt]]] = Field(min_length=1)


@dataclass(frozen=True)
class CellResult:
    """Une ligne dans un sens : nombres par groupe, vérité et comptage."""

    line_id: str
    direction: str
    truth_by_group: dict[str, int]
    counted_by_group: dict[str, int]

    @property
    def truth(self) -> int:
        return sum(self.truth_by_group.values())

    @property
    def counted(self) -> int:
        return sum(self.counted_by_group.values())

    @property
    def error(self) -> int:
        """Positif : véhicules en trop ; négatif : véhicules manqués."""
        return self.counted - self.truth

    @property
    def class_absolute_error(self) -> int:
        groups = set(self.truth_by_group) | set(self.counted_by_group)
        return sum(
            abs(self.counted_by_group.get(g, 0) - self.truth_by_group.get(g, 0)) for g in groups
        )


@dataclass(frozen=True)
class EvaluationReport:
    cells: list[CellResult]

    @property
    def truth_total(self) -> int:
        return sum(c.truth for c in self.cells)

    @property
    def counted_total(self) -> int:
        return sum(c.counted for c in self.cells)

    @property
    def net_error(self) -> int:
        return self.counted_total - self.truth_total

    @property
    def absolute_error(self) -> int:
        """Somme des |écarts| par ligne et sens : un excès ne compense pas un manque ailleurs."""
        return sum(abs(c.error) for c in self.cells)

    @property
    def mae(self) -> float:
        """Écart absolu moyen par case (ligne, sens)."""
        return self.absolute_error / len(self.cells) if self.cells else 0.0

    @property
    def relative_error(self) -> float | None:
        """Erreur absolue rapportée au nombre réel de véhicules ; None s'il n'y en a aucun."""
        return self.absolute_error / self.truth_total if self.truth_total else None

    @property
    def class_absolute_error(self) -> int:
        return sum(c.class_absolute_error for c in self.cells)

    def to_dict(self) -> dict[str, Any]:
        return {
            "truth_total": self.truth_total,
            "counted_total": self.counted_total,
            "net_error": self.net_error,
            "absolute_error": self.absolute_error,
            "mae": self.mae,
            "relative_error": self.relative_error,
            "class_absolute_error": self.class_absolute_error,
            "cells": [
                {
                    "line_id": c.line_id,
                    "direction": c.direction,
                    "truth": c.truth,
                    "counted": c.counted,
                    "error": c.error,
                    "truth_by_group": c.truth_by_group,
                    "counted_by_group": c.counted_by_group,
                }
                for c in self.cells
            ],
        }


def evaluate(events: Iterable[CrossingEvent], truth: GroundTruth) -> EvaluationReport:
    counted: Counter[tuple[str, str, str]] = Counter()
    for e in events:
        if e.camera_id != truth.camera_id:
            raise ValueError(
                f"passage de la caméra '{e.camera_id}', vérité terrain de '{truth.camera_id}'"
            )
        if e.line_id not in truth.counts:
            raise ValueError(f"ligne '{e.line_id}' absente de la vérité terrain")
        group = CLASS_GROUPS.get(e.class_name, OTHER_GROUP)
        counted[(e.line_id, e.direction, group)] += 1

    truth_cells: dict[tuple[str, str], dict[str, int]] = {
        (line, d): {str(g): n for g, n in groups.items()}
        for line, dirs in truth.counts.items()
        for d, groups in dirs.items()
    }
    keys = set(truth_cells) | {(line, d) for line, d, _ in counted}
    cells = []
    for line_id, direction in sorted(keys):
        truth_groups = truth_cells.get((line_id, direction), {})
        counted_groups = {
            g: n for (ln, d, g), n in sorted(counted.items()) if (ln, d) == (line_id, direction)
        }
        cells.append(CellResult(line_id, direction, truth_groups, counted_groups))
    return EvaluationReport(cells)


def load_events(path: str | Path) -> list[CrossingEvent]:
    """Lit un fichier JSONL produit par `traffic-agent count` (lignes vides ignorées)."""
    with Path(path).open(encoding="utf-8") as f:
        return [CrossingEvent(**json.loads(line)) for line in f if line.strip()]


def load_ground_truth(path: str | Path) -> GroundTruth:
    with Path(path).open(encoding="utf-8") as f:
        return GroundTruth.model_validate(yaml.safe_load(f))
