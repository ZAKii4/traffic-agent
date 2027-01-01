"""Ce que coûtent les faux négatifs (véhicules manqués) et les faux positifs (comptés en trop).

Méthode du cours (chapitre 13) : coût = FN x coût d'un manqué + FP x coût d'une fausse alerte.
Les détections enregistrées à bas seuil sont filtrées à chaque seuil, puis rejouées dans le vrai
pipeline et comparées à la fiche humaine. Vidéo de développement uniquement.

    uv run python training/cout_erreurs.py --detections DETECTIONS.npz \
        --video data/test_maroc/maroc_01.mp4 --camera lissasfa-passerelle \
        --fiche data/ground_truth/maroc_01_zakaria.passages.json --sortie runs/couts/couts.json
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from unittest.mock import patch

import numpy as np
import supervision as sv
from trackers import ByteTrackTracker

sys.path.insert(0, str(Path(__file__).parent))
from evaluer_rejeu import match

from traffic_agent.config import load_config
from traffic_agent.evaluation import CLASS_GROUPS
from traffic_agent.vision import pipeline

THRESHOLDS = [round(0.05 * i, 2) for i in range(1, 17)]
# Seuil à partir duquel ByteTrack ouvre un suivi (0,7 par défaut) : il masque celui du détecteur.
ACTIVATIONS = (0.6, 0.65, 0.7, 0.75, 0.8)
RATIOS = (0.5, 1, 3, 7, 20)  # coût d'un véhicule manqué / coût d'un véhicule compté en trop


def cost(fn: int, fp: int, miss_cost: float, false_cost: float) -> float:
    return fn * miss_cost + fp * false_cost


def theoretical_threshold(miss_cost: float, false_cost: float) -> float:
    """Seuil le moins cher si les confiances étaient de vraies probabilités (calibrées)."""
    return false_cost / (false_cost + miss_cost)


def cheapest(rows: list[dict[str, Any]], miss_cost: float, false_cost: float) -> dict[str, Any]:
    """Seuil de plus faible coût ; à coût égal, le plus haut."""
    return min(rows, key=lambda r: (cost(r["fn"], r["fp"], miss_cost, false_cost), -r["seuil"]))


def scores(vp: int, fn: int, fp: int) -> dict[str, float]:
    recall = vp / (vp + fn) if vp + fn else 0.0
    precision = vp / (vp + fp) if vp + fp else 0.0
    f1 = 2 * recall * precision / (recall + precision) if recall + precision else 0.0
    return {"rappel": round(recall, 3), "precision": round(precision, 3), "f1": round(f1, 3)}


def class_errors(events: list[dict[str, Any]], passages: list[dict[str, Any]]) -> dict[str, Any]:
    """VP, FN et FP par classe : une classe fausse compte des deux côtés."""
    groups = dict.fromkeys(CLASS_GROUPS.values())
    table = {g: {"vp": 0, "fn": 0, "fp": 0} for g in groups}
    for truth, found in match(events, passages):
        real = truth["vehicle"] if truth else None
        seen = CLASS_GROUPS[found["class_name"]] if found else None
        if real is not None and real == seen:
            table[real]["vp"] += 1
            continue
        if real is not None:
            table[real]["fn"] += 1
        if seen is not None:
            table[seen]["fp"] += 1
    return table


def above(data: dict[str, Any], threshold: float) -> dict[str, Any]:
    keep = data["conf"] >= threshold
    return {k: data[k][keep] for k in ("frame", "xyxy", "conf", "cls")}


class Recorded:
    """Détecteur factice : rend les détections enregistrées, image par image."""

    def __init__(self, data: dict[str, Any], names: dict[int, str]) -> None:
        self.names, self._data, self._index = names, data, 0

    def detect(self, _: np.ndarray) -> sv.Detections:
        keep = self._data["frame"] == self._index
        self._index += 1
        return sv.Detections(
            xyxy=self._data["xyxy"][keep],
            confidence=self._data["conf"][keep],
            class_id=self._data["cls"][keep],
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detections", type=Path, required=True)
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--camera", required=True)
    parser.add_argument("--fiche", type=Path, required=True)
    parser.add_argument("--sortie", type=Path)
    args = parser.parse_args()
    if "maroc_02" in f"{args.video.name} {args.fiche.name} {args.detections.name}":
        raise SystemExit("maroc_02 est réservée au test officiel")
    with np.load(args.detections) as stored:
        data = {k: stored[k] for k in stored.files}
    names = {int(k): v for k, v in json.loads(str(data["names"])).items()}
    camera = load_config().camera(args.camera).model_copy(update={"stride": 1})
    info = sv.VideoInfo.from_video_path(str(args.video))
    passages = json.loads(args.fiche.read_text(encoding="utf-8"))["passages"]
    blank = np.zeros((1, 1, 3), np.uint8)

    def run(threshold: float, activation: float) -> dict[str, Any]:
        frames = (blank for _ in range(int(data["total"])))
        detector = Recorded(above(data, threshold), names)
        tracker = ByteTrackTracker(track_activation_threshold=activation)
        with patch.object(pipeline, "ByteTrackTracker", lambda: tracker):
            found = list(
                pipeline.count_frames(frames, info.fps, info.width, info.height, camera, detector)
            )
        events = [e.__dict__ for e in found]
        pairs = match(events, passages)
        fn, fp = sum(f is None for _, f in pairs), sum(t is None for t, _ in pairs)
        vp = len(pairs) - fn - fp
        row = {"detecteur": threshold, "suivi": activation, "vp": vp, "fn": fn, "fp": fp}
        return row | scores(vp, fn, fp) | {"classes": class_errors(events, passages)}

    by_detector = [run(t, 0.7) | {"seuil": t} for t in THRESHOLDS]
    by_tracker = [run(0.25, a) | {"seuil": a} for a in ACTIVATIONS]
    current = next(r for r in by_tracker if r["suivi"] == 0.7)
    for title, rows in (
        ("seuil du détecteur (suivi à 0,7)", by_detector),
        ("seuil du suivi (détecteur à 0,25)", by_tracker),
    ):
        print(f"\n| {title} | VP | FN | FP | rappel | précision | F1 |")
        print("| --- | --- | --- | --- | --- | --- | --- |")
        for r in rows:
            cells = (r["seuil"], r["vp"], r["fn"], r["fp"], r["rappel"], r["precision"], r["f1"])
            print("| " + " | ".join(str(c) for c in cells) + " |")
    print("\n| coût FN / coût FP | seuil du suivi le moins cher | coût | coût actuel (0,7) |")
    print("| --- | --- | --- | --- |")
    for ratio in RATIOS:
        best = cheapest(by_tracker, ratio, 1)
        now = cost(current["fn"], current["fp"], ratio, 1)
        print(
            f"| {ratio} | {best['seuil']} | {cost(best['fn'], best['fp'], ratio, 1):g} | {now:g} |"
        )
    print("\n| classe (réglages actuels) | VP | FN | FP | rappel | précision |")
    print("| --- | --- | --- | --- | --- | --- |")
    for group, c in current["classes"].items():
        s = scores(**c)
        measured = sum(c.values()) > 0
        recall = s["rappel"] if measured else "non mesuré"
        precision = s["precision"] if c["vp"] + c["fp"] else "non mesuré"
        print(f"| {group} | {c['vp']} | {c['fn']} | {c['fp']} | {recall} | {precision} |")
    if args.sortie:
        args.sortie.parent.mkdir(parents=True, exist_ok=True)
        args.sortie.write_text(
            json.dumps({"detecteur": by_detector, "suivi": by_tracker}, indent=1), encoding="utf-8"
        )


if __name__ == "__main__":
    main()
