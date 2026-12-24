"""Opérations typées sur `sv.Detections` (supervision les annote de façon trop large pour mypy)."""

from collections.abc import Sequence

import numpy as np
import supervision as sv


def select(detections: sv.Detections, mask: np.ndarray) -> sv.Detections:
    """Sous-ensemble des détections désignées par un masque booléen."""
    subset = detections[mask]
    if not isinstance(subset, sv.Detections):  # indexation par masque : toujours des Detections
        raise TypeError("masque invalide pour sv.Detections")
    return subset


def class_ids(detections: sv.Detections) -> np.ndarray:
    """Classes des détections ; un détecteur qui n'en donne pas est une erreur de contrat."""
    if detections.class_id is None:
        raise ValueError("le détecteur doit fournir class_id")
    return detections.class_id


def keep_classes(detections: sv.Detections, classes: Sequence[int]) -> sv.Detections:
    """Ne garde que les détections dont la classe est dans `classes`."""
    if len(detections) == 0:
        return detections
    return select(detections, np.isin(class_ids(detections), classes))


def confidences(detections: sv.Detections) -> np.ndarray:
    if detections.confidence is None:
        raise ValueError("le détecteur doit fournir confidence")
    return detections.confidence
