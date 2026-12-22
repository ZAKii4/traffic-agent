"""Extraction d'images floutées pour l'annotation (étape G).

Règle : une image n'est écrite sur le disque qu'après floutage (loi 09-08). Les images
quasi identiques à la précédente retenue (trafic arrêté, caméra fixe) sont ignorées avant le
floutage, pour ne pas gaspiller de calcul ni gonfler le jeu de données.
"""

import csv
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from traffic_agent.privacy.anonymizer import AnonymizationReport

MANIFEST_FIELDS = ["video_id", "time_s", "file", "faces", "plates", "fallbacks"]


class AnonymizerLike(Protocol):
    def anonymize(self, frame: np.ndarray) -> tuple[np.ndarray, AnonymizationReport]: ...


@dataclass(frozen=True)
class ExtractedFrame:
    video_id: str
    time_s: float
    path: Path
    report: AnonymizationReport


def frame_step(fps: float, every_s: float) -> int:
    """Nombre d'images vidéo entre deux images extraites (au moins 1)."""
    if every_s <= 0:
        raise ValueError("La cadence d'extraction doit être positive")
    return max(1, round(fps * every_s))


def _thumbnail(frame: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (64, 36), interpolation=cv2.INTER_AREA).astype(np.int16)


def extract_frames(
    frames: Iterable[tuple[int, np.ndarray]],
    fps: float,
    video_id: str,
    out_dir: Path,
    anonymizer: AnonymizerLike,
    dup_threshold: float = 3.0,
    jpeg_quality: int = 92,
) -> list[ExtractedFrame]:
    """Floute puis écrit chaque image retenue ; `frames` donne (indice dans la vidéo, image).

    `dup_threshold` : écart moyen (niveaux de gris, 0-255) sous lequel une image est un doublon
    de la précédente retenue ; 0 garde tout.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[ExtractedFrame] = []
    previous: np.ndarray | None = None
    for index, frame in frames:
        thumbnail = _thumbnail(frame)
        if previous is not None and np.abs(thumbnail - previous).mean() < dup_threshold:
            continue
        blurred, report = anonymizer.anonymize(frame)
        time_s = round(index / fps, 1)
        path = out_dir / f"{video_id}_{time_s:08.1f}.jpg"
        cv2.imwrite(str(path), blurred, [cv2.IMWRITE_JPEG_QUALITY, jpeg_quality])
        extracted.append(ExtractedFrame(video_id, time_s, path, report))
        previous = thumbnail
    _write_manifest(out_dir / "manifest.csv", extracted)
    return extracted


def _write_manifest(path: Path, frames: list[ExtractedFrame]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        for frame in frames:
            writer.writerow(
                {
                    "video_id": frame.video_id,
                    "time_s": frame.time_s,
                    "file": frame.path.name,
                    "faces": frame.report.faces,
                    "plates": frame.report.plates,
                    "fallbacks": frame.report.fallbacks,
                }
            )


FrameStream = Iterator[tuple[int, np.ndarray]]


def read_video_frames(path: Path, every_s: float) -> tuple[float, FrameStream]:
    """Ouvre la vidéo ; renvoie sa cadence et les images à extraire (seules elles sont décodées)."""
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError(f"Vidéo illisible : {path}")
    fps = capture.get(cv2.CAP_PROP_FPS) or 25.0
    step = frame_step(fps, every_s)

    def frames() -> FrameStream:
        index = 0
        try:
            while capture.grab():
                if index % step == 0:
                    ok, frame = capture.retrieve()
                    if ok:
                        yield index, frame
                index += 1
        finally:
            capture.release()

    return fps, frames()
