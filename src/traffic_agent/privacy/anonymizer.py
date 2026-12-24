"""Floutage des visages et des plaques d'immatriculation (loi 09-08, CNDP).

Trois sources de zones à flouter :
- les visages trouvés par un détecteur de visages ;
- les plaques trouvées par un détecteur de plaques ;
- un filet de sécurité : le bas-centre de chaque véhicule assez grand pour qu'une plaque y soit
  lisible, car le détecteur de plaques en manque sur les plaques marocaines (essai du 22/12/2026,
  voir docs/experiments.md).

Le floutage est irréversible : pixellisation puis flou gaussien.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import cv2
import numpy as np
import supervision as sv

from traffic_agent.settings import PrivacySettings
from traffic_agent.vision.detections import keep_classes
from traffic_agent.vision.detector import DetectorLike


@dataclass(frozen=True)
class Box:
    """Rectangle en pixels, x2 et y2 exclus."""

    x1: int
    y1: int
    x2: int
    y2: int

    @property
    def width(self) -> int:
        return self.x2 - self.x1

    @property
    def height(self) -> int:
        return self.y2 - self.y1


@dataclass(frozen=True)
class AnonymizationReport:
    """Nombre de zones floutées, par origine."""

    faces: int
    plates: int
    fallbacks: int

    @property
    def total(self) -> int:
        return self.faces + self.plates + self.fallbacks


def pad_box(box: Box, padding: float, width: int, height: int) -> Box:
    """Agrandit la boîte de `padding` (fraction de sa taille) par côté, sans sortir de l'image."""
    dx = round(box.width * padding)
    dy = round(box.height * padding)
    return Box(
        max(0, box.x1 - dx),
        max(0, box.y1 - dy),
        min(width, box.x2 + dx),
        min(height, box.y2 + dy),
    )


def plate_fallback_box(vehicle: Box, min_px: int) -> Box | None:
    """Bande où se trouve la plaque (avant ou arrière) : 15-85 % en largeur, 65-100 % en hauteur."""
    if vehicle.width < min_px:
        return None
    return Box(
        vehicle.x1 + round(vehicle.width * 0.15),
        vehicle.y1 + round(vehicle.height * 0.65),
        vehicle.x1 + round(vehicle.width * 0.85),
        vehicle.y2,
    )


def blur_regions(frame: np.ndarray, boxes: Iterable[Box]) -> np.ndarray:
    """Renvoie une copie de l'image où chaque zone est pixellisée puis floutée."""
    out = frame.copy()
    height, width = frame.shape[:2]
    for box in boxes:
        x1, y1 = max(0, box.x1), max(0, box.y1)
        x2, y2 = min(width, box.x2), min(height, box.y2)
        w, h = x2 - x1, y2 - y1
        if w < 2 or h < 2:
            continue
        roi = out[y1:y2, x1:x2]
        block = max(4, min(w, h) // 4)
        small = cv2.resize(
            roi, (max(1, w // block), max(1, h // block)), interpolation=cv2.INTER_AREA
        )
        pixelated = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
        kernel = max(3, (min(w, h) // 2) | 1)  # impair
        out[y1:y2, x1:x2] = cv2.GaussianBlur(pixelated, (kernel, kernel), 0)
    return out


def _boxes(detections: sv.Detections) -> list[Box]:
    return [Box(*map(int, xyxy)) for xyxy in np.round(detections.xyxy)]


class Anonymizer:
    """Applique les trois sources de floutage à une image."""

    def __init__(
        self,
        face_detector: DetectorLike,
        plate_detector: DetectorLike,
        vehicle_detector: DetectorLike,
        vehicle_classes: Sequence[int],
        settings: PrivacySettings,
    ) -> None:
        self.face_detector = face_detector
        self.plate_detector = plate_detector
        self.vehicle_detector = vehicle_detector
        self.vehicle_classes = list(vehicle_classes)
        self.settings = settings

    def anonymize(self, frame: np.ndarray) -> tuple[np.ndarray, AnonymizationReport]:
        height, width = frame.shape[:2]
        padding = self.settings.box_padding
        faces = [
            pad_box(b, padding, width, height) for b in _boxes(self.face_detector.detect(frame))
        ]
        plates = [
            pad_box(b, padding, width, height) for b in _boxes(self.plate_detector.detect(frame))
        ]
        vehicles = self.vehicle_detector.detect(frame)
        vehicles = keep_classes(vehicles, self.vehicle_classes)
        fallbacks = [
            box
            for vehicle in _boxes(vehicles)
            if (box := plate_fallback_box(vehicle, self.settings.plate_fallback_min_px)) is not None
        ]
        blurred = blur_regions(frame, [*faces, *plates, *fallbacks])
        return blurred, AnonymizationReport(len(faces), len(plates), len(fallbacks))


def build_anonymizer(privacy: PrivacySettings, vehicle_detector: DetectorLike) -> Anonymizer:
    """Construit le floutage avec les modèles ONNX visages et plaques (sur CPU, onnxruntime)."""
    from traffic_agent.vision.detector import YoloDetector

    def onnx(weights: str, conf: float) -> YoloDetector:
        return YoloDetector(weights, imgsz=privacy.privacy_imgsz, conf=conf, device="cpu")

    return Anonymizer(
        face_detector=onnx(privacy.face_weights, privacy.face_conf),
        plate_detector=onnx(privacy.plate_weights, privacy.plate_conf),
        vehicle_detector=vehicle_detector,
        vehicle_classes=privacy.plate_vehicle_classes,
        settings=privacy,
    )
