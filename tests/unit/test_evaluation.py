"""Comparaison des passages comptés à une vérité terrain (comptage humain)."""

import json
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from traffic_agent.evaluation import (
    GroundTruth,
    evaluate,
    load_events,
    load_ground_truth,
)
from traffic_agent.vision.counter import CrossingEvent

CAMERA = "cam"


def truth(counts: dict[str, dict[str, dict[str, int]]]) -> GroundTruth:
    return GroundTruth.model_validate({"video": "v.mp4", "camera_id": CAMERA, "counts": counts})


def event(line: str, direction: str, class_name: str, track: int = 0) -> CrossingEvent:
    return CrossingEvent(CAMERA, line, track, class_name, direction, 1.0)


def test_comptage_parfait() -> None:
    gt = truth({"a": {"in": {"voiture": 2, "poids_lourd": 1}}})
    events = [event("a", "in", "car"), event("a", "in", "car"), event("a", "in", "truck")]
    report = evaluate(events, gt)
    assert (report.truth_total, report.counted_total) == (3, 3)
    assert report.absolute_error == 0
    assert report.relative_error == 0
    assert report.class_absolute_error == 0


def test_erreurs_qui_se_compensent_ne_sont_pas_cachees() -> None:
    # Un véhicule de trop sur une ligne, un de moins sur l'autre : total juste, deux erreurs.
    gt = truth({"a": {"in": {"voiture": 2}}, "b": {"out": {"voiture": 2}}})
    events = [event("a", "in", "car")] * 3 + [event("b", "out", "car")]
    report = evaluate(events, gt)
    assert report.net_error == 0
    assert report.absolute_error == 2
    assert report.relative_error == pytest.approx(0.5)
    assert report.mae == pytest.approx(1.0)  # moyenne des |écarts| sur les 2 cases
    errors = {(c.line_id, c.direction): c.error for c in report.cells}
    assert errors == {("a", "in"): 1, ("b", "out"): -1}


def test_erreur_de_classe_sans_erreur_de_comptage() -> None:
    # Une camionnette comptée « truck » alors que l'humain l'a notée « voiture ».
    gt = truth({"a": {"in": {"voiture": 1}}})
    report = evaluate([event("a", "in", "truck")], gt)
    assert report.absolute_error == 0
    assert report.class_absolute_error == 2  # une voiture manquante, un poids lourd en trop


def test_bus_et_camion_regroupes_moto_et_velo_separes() -> None:
    gt = truth({"a": {"in": {"poids_lourd": 2, "moto": 1, "velo": 1}}})
    events = [
        event("a", "in", "bus"),
        event("a", "in", "truck"),
        event("a", "in", "motorcycle"),
        event("a", "in", "bicycle"),
    ]
    assert evaluate(events, gt).class_absolute_error == 0


def test_sens_absent_de_la_verite_compte_comme_zero() -> None:
    gt = truth({"a": {"in": {"voiture": 1}}})
    report = evaluate([event("a", "in", "car"), event("a", "out", "car")], gt)
    cells = {(c.line_id, c.direction): (c.truth, c.counted) for c in report.cells}
    assert cells == {("a", "in"): (1, 1), ("a", "out"): (0, 1)}
    assert report.absolute_error == 1


def test_ligne_inconnue_de_la_verite_refusee() -> None:
    with pytest.raises(ValueError, match="z"):
        evaluate([event("z", "in", "car")], truth({"a": {"in": {"voiture": 1}}}))


def test_autre_camera_refusee() -> None:
    other = CrossingEvent("autre", "a", 0, "car", "in", 1.0)
    with pytest.raises(ValueError, match="autre"):
        evaluate([other], truth({"a": {"in": {"voiture": 1}}}))


def test_verite_sans_vehicule_donne_erreur_relative_nulle() -> None:
    report = evaluate([], truth({"a": {"in": {"voiture": 0}}}))
    assert report.relative_error is None


@pytest.mark.parametrize(
    "counts",
    [
        {"a": {"in": {"voiture": -1}}},  # négatif
        {"a": {"in": {"taxi": 1}}},  # classe inconnue
        {"a": {"nord": {"voiture": 1}}},  # sens inconnu
    ],
)
def test_verite_invalide_refusee(counts: dict[str, dict[str, dict[str, int]]]) -> None:
    with pytest.raises(ValidationError):
        truth(counts)


def test_lecture_des_fichiers(tmp_path: Path) -> None:
    events_path = tmp_path / "events.jsonl"
    events_path.write_text(
        json.dumps(
            {
                "camera_id": CAMERA,
                "line_id": "a",
                "track_id": 3,
                "class_name": "car",
                "direction": "in",
                "video_time_s": 2.5,
            }
        )
        + "\n\n",
        encoding="utf-8",
    )
    truth_path = tmp_path / "truth.yaml"
    truth_path.write_text(
        yaml.safe_dump(
            {
                "video": "v.mp4",
                "camera_id": CAMERA,
                "counted_by": "équipe",
                "counts": {"a": {"in": {"voiture": 1}}},
            },
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    report = evaluate(load_events(events_path), load_ground_truth(truth_path))
    assert report.absolute_error == 0
    assert report.to_dict()["truth_total"] == 1
