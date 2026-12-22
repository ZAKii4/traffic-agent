"""Enregistrement des vidéos envoyées et sonde OpenCV, sans modèle."""

import asyncio
import hashlib
from pathlib import Path

import cv2
import numpy as np
import pytest

from traffic_agent.services.videos import (
    InvalidVideo,
    VideoTooLarge,
    probe_video,
    save_upload,
)


class FakeUpload:
    """Imite UploadFile.read : renvoie le contenu par morceaux."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.offset = 0

    async def read(self, size: int = -1) -> bytes:
        chunk = self.data[self.offset : self.offset + size]
        self.offset += len(chunk)
        return chunk


def write_video(path: Path, frames: int = 30, fps: float = 10, size: tuple[int, int] = (64, 48)):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, size)
    for i in range(frames):
        writer.write(np.full((size[1], size[0], 3), i * 5 % 256, dtype=np.uint8))
    writer.release()


def test_enregistre_par_morceaux_et_calcule_l_empreinte(tmp_path: Path) -> None:
    data = bytes(range(256)) * 5000  # 1,28 Mo : plusieurs morceaux
    stored = asyncio.run(
        save_upload(FakeUpload(data), tmp_path, max_bytes=len(data), suffix=".mp4")
    )
    assert stored.path.parent == tmp_path and stored.path.suffix == ".mp4"
    assert stored.path.read_bytes() == data
    assert stored.sha256 == hashlib.sha256(data).hexdigest()
    assert stored.size_bytes == len(data)


def test_trop_lourd_refuse_et_rien_ne_reste(tmp_path: Path) -> None:
    with pytest.raises(VideoTooLarge):
        asyncio.run(save_upload(FakeUpload(b"x" * 1001), tmp_path, max_bytes=1000, suffix=".mp4"))
    assert list(tmp_path.iterdir()) == []


def test_sonde_une_vraie_video(tmp_path: Path) -> None:
    chemin = tmp_path / "v.avi"
    write_video(chemin, frames=30, fps=10)
    info = probe_video(chemin)
    assert (info.width, info.height, info.frame_count) == (64, 48, 30)
    assert info.fps == pytest.approx(10)
    assert info.duration_s == pytest.approx(3)


def test_fichier_qui_n_est_pas_une_video(tmp_path: Path) -> None:
    chemin = tmp_path / "faux.mp4"
    chemin.write_bytes(b"pas une video")
    with pytest.raises(InvalidVideo):
        probe_video(chemin)
