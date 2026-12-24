"""Opérations typées sur les détections : filtrage par classe et contrat du détecteur."""

import numpy as np
import pytest
import supervision as sv

from traffic_agent.vision.detections import class_ids, confidences, keep_classes, select


def detections(classes: list[int]) -> sv.Detections:
    n = len(classes)
    return sv.Detections(
        xyxy=np.tile([0.0, 0.0, 10.0, 10.0], (n, 1)).reshape(n, 4),
        confidence=np.full(n, 0.9),
        class_id=np.array(classes, dtype=int),
    )


def test_garde_seulement_les_classes_demandees() -> None:
    kept = keep_classes(detections([2, 0, 7, 0]), [2, 7])
    assert class_ids(kept).tolist() == [2, 7]


def test_aucune_detection() -> None:
    assert len(keep_classes(detections([]), [2])) == 0


def test_select_par_masque() -> None:
    assert len(select(detections([1, 2, 3]), np.array([True, False, True]))) == 2


def test_detecteur_sans_classe_ni_confiance_refuse() -> None:
    nues = sv.Detections(xyxy=np.array([[0.0, 0.0, 1.0, 1.0]]))
    with pytest.raises(ValueError, match="class_id"):
        keep_classes(nues, [2])
    with pytest.raises(ValueError, match="confidence"):
        confidences(nues)
