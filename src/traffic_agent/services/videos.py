"""Vidéos envoyées à l'API : enregistrement en flux (taille limitée, empreinte) et vérification."""

import hashlib
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import cv2

CHUNK_BYTES = 1024 * 1024


class AsyncReadable(Protocol):
    async def read(self, size: int = -1) -> bytes: ...


class VideoTooLarge(Exception):
    """Le fichier dépasse la taille maximale autorisée."""


class InvalidVideo(ValueError):
    """Le fichier ne peut pas être lu comme une vidéo."""


@dataclass(frozen=True)
class StoredVideo:
    path: Path
    sha256: str
    size_bytes: int


@dataclass(frozen=True)
class VideoInfo:
    fps: float
    frame_count: int
    width: int
    height: int

    @property
    def duration_s(self) -> float:
        return self.frame_count / self.fps


async def save_upload(
    upload: AsyncReadable, dest_dir: Path, max_bytes: int, suffix: str
) -> StoredVideo:
    """Écrit le fichier par morceaux sans jamais tout garder en mémoire.

    S'arrête dès que la limite est dépassée et supprime alors le fichier partiel.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"{uuid.uuid4().hex}{suffix}"
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("wb") as f:
            while chunk := await upload.read(CHUNK_BYTES):
                size += len(chunk)
                if size > max_bytes:
                    raise VideoTooLarge
                digest.update(chunk)
                f.write(chunk)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return StoredVideo(path, digest.hexdigest(), size)


def probe_video(path: Path) -> VideoInfo:
    """Vérifie que le fichier est une vidéo lisible : une image décodée, cadence et longueur."""
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise InvalidVideo("Vidéo illisible")
        ok, frame = capture.read()
        fps = capture.get(cv2.CAP_PROP_FPS)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if not ok or frame is None or fps <= 0 or frame_count <= 0:
            raise InvalidVideo("Vidéo illisible")
        height, width = frame.shape[:2]
        return VideoInfo(fps=fps, frame_count=frame_count, width=width, height=height)
    finally:
        capture.release()
