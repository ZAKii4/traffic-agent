"""Floutage des visages et des plaques : géométrie et pixels, avec de faux détecteurs."""

import numpy as np
import pytest
import supervision as sv

from traffic_agent.privacy.anonymizer import (
    Anonymizer,
    Box,
    blur_regions,
    pad_box,
    plate_fallback_box,
)
from traffic_agent.settings import PrivacySettings

CAR, PERSON, MOTORCYCLE = 2, 0, 3


class FakeDetector:
    names = {0: "objet"}

    def __init__(self, boxes: list[tuple[int, int, int, int]], class_ids: list[int] | None = None):
        self.boxes = boxes
        self.class_ids = class_ids or [0] * len(boxes)
        self.calls = 0

    def detect(self, frame: np.ndarray) -> sv.Detections:
        self.calls += 1
        if not self.boxes:
            return sv.Detections.empty()
        return sv.Detections(
            xyxy=np.array(self.boxes, dtype=float),
            class_id=np.array(self.class_ids),
            confidence=np.ones(len(self.boxes)),
        )


def damier(height: int = 200, width: int = 300) -> np.ndarray:
    """Image très texturée : un flou s'y voit forcément."""
    yy, xx = np.indices((height, width))
    return (((yy // 2 + xx // 2) % 2) * 255).astype(np.uint8)[..., None].repeat(3, axis=2)


def test_pad_box_agrandit_et_reste_dans_l_image() -> None:
    assert pad_box(Box(100, 100, 200, 150), 0.1, 300, 200) == Box(90, 95, 210, 155)
    assert pad_box(Box(0, 0, 50, 50), 0.5, 60, 60) == Box(0, 0, 60, 60)


def test_pas_de_filet_sous_le_seuil_de_largeur() -> None:
    assert plate_fallback_box(Box(0, 0, 79, 60), min_px=80) is None


def test_filet_sur_le_bas_centre_du_vehicule() -> None:
    assert plate_fallback_box(Box(100, 100, 300, 200), min_px=80) == Box(130, 165, 270, 200)


def test_le_flou_change_la_zone_et_rien_d_autre() -> None:
    image = damier()
    floue = blur_regions(image, [Box(50, 40, 150, 120)])
    masque = np.zeros(image.shape[:2], dtype=bool)
    masque[40:120, 50:150] = True
    assert not np.array_equal(floue[masque], image[masque])
    assert np.array_equal(floue[~masque], image[~masque])
    assert floue[masque].std() < image[masque].std() / 4  # le motif a disparu


def test_le_flou_ne_modifie_pas_l_image_d_origine() -> None:
    image = damier()
    copie = image.copy()
    blur_regions(image, [Box(0, 0, 100, 100)])
    assert np.array_equal(image, copie)


@pytest.mark.parametrize("box", [Box(10, 10, 10, 50), Box(10, 10, 11, 11), Box(250, 150, 400, 400)])
def test_zones_vides_minuscules_ou_debordantes_sans_erreur(box: Box) -> None:
    blur_regions(damier(), [box])


def anonymizer(face: FakeDetector, plate: FakeDetector, vehicle: FakeDetector) -> Anonymizer:
    settings = PrivacySettings(box_padding=0, plate_fallback_min_px=80)
    return Anonymizer(face, plate, vehicle, vehicle_classes=[CAR, MOTORCYCLE], settings=settings)


def test_floute_visages_plaques_et_filet_et_compte_les_zones() -> None:
    image = damier()
    anon = anonymizer(
        face=FakeDetector([(10, 10, 40, 40)]),
        plate=FakeDetector([(200, 20, 240, 35)]),
        vehicle=FakeDetector([(100, 100, 300, 200), (0, 150, 30, 190)], [CAR, CAR]),
    )
    floue, rapport = anon.anonymize(image)
    assert (rapport.faces, rapport.plates, rapport.fallbacks) == (1, 1, 1)  # 2e voiture trop petite
    for x1, y1, x2, y2 in [(10, 10, 40, 40), (200, 20, 240, 35), (130, 165, 270, 200)]:
        assert not np.array_equal(floue[y1:y2, x1:x2], image[y1:y2, x1:x2])
    assert np.array_equal(floue[60:90, 50:90], image[60:90, 50:90])  # zone sans détection


def test_le_filet_ignore_les_classes_qui_ne_sont_pas_des_vehicules() -> None:
    anon = anonymizer(
        face=FakeDetector([]),
        plate=FakeDetector([]),
        vehicle=FakeDetector([(100, 100, 300, 200)], [PERSON]),
    )
    image = damier()
    floue, rapport = anon.anonymize(image)
    assert rapport.fallbacks == 0
    assert np.array_equal(floue, image)


def test_sans_detection_l_image_est_rendue_identique() -> None:
    anon = anonymizer(FakeDetector([]), FakeDetector([]), FakeDetector([]))
    image = damier()
    floue, rapport = anon.anonymize(image)
    assert np.array_equal(floue, image)
    assert rapport.total == 0
