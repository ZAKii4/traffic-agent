"""Enregistre les détections de RF-DETR Nano (format de `suivi_experiences.py`) et sa latence.

À lancer dans un environnement séparé (`uv pip install rfdetr`), le projet n'en dépend pas.

    python training/rfdetr_detections.py detecter --video vehicles.mp4 --cache runs/lot21
    python training/rfdetr_detections.py latence --video vehicles.mp4 --device cpu
"""

import argparse
import json
import statistics
import time
from itertools import islice
from pathlib import Path

import numpy as np
import supervision as sv
from rfdetr import RFDETRNano

# RF-DETR garde les 91 identifiants d'origine de COCO ; le projet utilise les 80 de YOLO.
TO_YOLO = {2: 1, 3: 2, 4: 3, 6: 5, 8: 7}
NAMES = {1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["detecter", "latence"])
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--device", default="mps")
    parser.add_argument("--cache", type=Path, default=Path("runs/lot21"))
    args = parser.parse_args()
    if "maroc_02" in args.video.stem or "night02" in args.video.stem:
        raise SystemExit("vidéo réservée au test")
    model = RFDETRNano(device=args.device)
    frames = sv.get_video_frames_generator(str(args.video))
    if args.action == "latence":
        times = []
        for frame in list(islice(frames, 45)):
            start = time.perf_counter()
            model.predict(frame[:, :, ::-1].copy(), threshold=0.25)
            times.append((time.perf_counter() - start) * 1000)
        times = times[5:]
        p95 = sorted(times)[int(0.95 * len(times)) - 1]
        print(
            f"rfdetr-nano {args.video.stem} {args.device} : médiane "
            f"{statistics.median(times):.1f} ms, p95 {p95:.1f} ms, n={len(times)}"
        )
        return
    parts: dict[str, list[np.ndarray]] = {"frame": [], "xyxy": [], "conf": [], "cls": []}
    total, start = 0, time.time()
    for i, frame in enumerate(frames):
        found, total = model.predict(frame[:, :, ::-1].copy(), threshold=0.25), i + 1
        keep = np.isin(found.class_id, list(TO_YOLO))
        parts["frame"].append(np.full(int(keep.sum()), i))
        parts["xyxy"].append(found.xyxy[keep])
        parts["conf"].append(found.confidence[keep])
        parts["cls"].append(np.array([TO_YOLO[int(c)] for c in found.class_id[keep]], dtype=int))
    args.cache.mkdir(parents=True, exist_ok=True)
    arrays = {key: np.concatenate(value) for key, value in parts.items()}
    path = args.cache / f"{args.video.stem}.rfdetr-nano.npz"
    np.savez_compressed(path, **arrays, total=total, names=json.dumps(NAMES))
    print(
        f"{args.video.name} rfdetr-nano {args.device} : {total} images, {time.time() - start:.0f} s"
    )


if __name__ == "__main__":
    main()
