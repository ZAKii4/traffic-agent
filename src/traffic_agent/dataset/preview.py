"""Planche d'aperçu : vignettes des images extraites, pour contrôler le floutage à l'œil."""

from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np


def contact_sheet(
    images: Sequence[Path], out_path: Path, columns: int = 4, thumb_width: int = 480
) -> Path:
    """Assemble les images en grille (de gauche à droite, puis de haut en bas)."""
    if not images:
        raise ValueError("Aucune image pour la planche d'aperçu")
    thumbs = []
    for path in images:
        image = cv2.imread(str(path))
        if image is None:
            raise ValueError(f"Image illisible : {path}")
        height = round(image.shape[0] * thumb_width / image.shape[1])
        thumbs.append(cv2.resize(image, (thumb_width, height), interpolation=cv2.INTER_AREA))
    cell_height = max(t.shape[0] for t in thumbs)
    rows = -(-len(thumbs) // columns)
    sheet = np.zeros((rows * cell_height, columns * thumb_width, 3), dtype=np.uint8)
    for i, thumb in enumerate(thumbs):
        row, col = divmod(i, columns)
        y, x = row * cell_height, col * thumb_width
        sheet[y : y + thumb.shape[0], x : x + thumb_width] = thumb
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out_path), sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return out_path
