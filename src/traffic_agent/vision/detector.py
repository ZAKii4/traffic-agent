"""Fine couche autour d'Ultralytics : le reste du code ne voit que des sv.Detections."""

from typing import Protocol

import numpy as np
import supervision as sv

from traffic_agent.settings import DetectorSettings


class DetectorLike(Protocol):
    """Ce que le pipeline attend d'un détecteur (remplaçable, ou simulé en test)."""

    names: dict[int, str]

    def detect(self, frame: np.ndarray) -> sv.Detections: ...


def best_device() -> str:
    import torch

    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class YoloDetector:
    def __init__(self, weights: str, imgsz: int, conf: float, device: str | None = None) -> None:
        from ultralytics.models import YOLO

        self.model = YOLO(
            weights, task="detect"
        )  # explicite : les .onnx ne l'indiquent pas toujours
        self.imgsz = imgsz
        self.conf = conf
        self.device = device or best_device()
        self.names: dict[int, str] = dict(self.model.names)

    def detect(self, frame: np.ndarray) -> sv.Detections:
        results = self.model(
            frame, imgsz=self.imgsz, conf=self.conf, device=self.device, verbose=False
        )
        return sv.Detections.from_ultralytics(next(iter(results)))


def build_detector(settings: DetectorSettings) -> DetectorLike:
    """Unique point de construction du détecteur (CLI et API)."""
    return YoloDetector(
        weights=settings.model_weights,
        imgsz=settings.model_imgsz,
        conf=settings.model_conf,
        device=settings.device,
    )
