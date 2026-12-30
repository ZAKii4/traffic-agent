r"""Expériences du Lot 2.1 sur le comptage : frame_rate du suivi, taille d'image et stride.

Les détections de YOLO26n sont enregistrées une seule fois par taille d'image, puis chaque réglage
est rejoué dessus avec le vrai pipeline du projet. Vidéos de développement uniquement.

    uv run python training/suivi_experiences.py detecter --video vehicles.mp4 \
        --imgsz 640 --cache DIR
    uv run python training/suivi_experiences.py rejouer --video vehicles.mp4 \
        --camera demo-autoroute --cache DIR
    uv run python training/suivi_experiences.py latence --video vehicles.mp4 --device cpu
"""

import argparse
import json
import statistics
import time
from itertools import islice
from pathlib import Path
from unittest.mock import patch

import numpy as np
import supervision as sv
from trackers import ByteTrackTracker

from traffic_agent.config import load_config
from traffic_agent.vision import pipeline
from traffic_agent.vision.detector import YoloDetector

# maroc_02 est réservée au test officiel : aucun réglage ne se choisit dessus.
FORBIDDEN = ("maroc_02", "night02")


class Replay:
    """Détecteur factice : rend les détections enregistrées, une image sur `stride`."""

    def __init__(self, path: Path, stride: int) -> None:
        data = np.load(path)
        self.names = {int(k): v for k, v in json.loads(str(data["names"])).items()}
        self._data, self._index, self._stride = {k: data[k] for k in data.files}, 0, stride

    def detect(self, _: np.ndarray) -> sv.Detections:
        keep = self._data["frame"] == self._index * self._stride
        self._index += 1
        return sv.Detections(
            xyxy=self._data["xyxy"][keep],
            confidence=self._data["conf"][keep],
            class_id=self._data["cls"][keep],
        )


def cache_file(cache: Path, video: Path, model: str) -> Path:
    return cache / f"{video.stem}.{model}.npz"


def detect(video: Path, imgsz: int, cache: Path) -> None:
    detector = YoloDetector("yolo26n.pt", imgsz, 0.25)
    frames, boxes, confs, classes = [], [], [], []
    start, total = time.time(), 0
    for i, frame in enumerate(sv.get_video_frames_generator(str(video))):
        found, total = detector.detect(frame), i + 1
        frames.append(np.full(len(found), i))
        boxes.append(found.xyxy)
        confs.append(found.confidence)
        classes.append(found.class_id)
    cache.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        cache_file(cache, video, f"yolo26n-{imgsz}"),
        frame=np.concatenate(frames),
        xyxy=np.concatenate(boxes),
        conf=np.concatenate(confs),
        cls=np.concatenate(classes),
        total=total,
        names=json.dumps(detector.names),
    )
    print(
        f"{video.name} {imgsz} px {detector.device} : {total} images, {time.time() - start:.0f} s"
    )


def replay(video: Path, camera_id: str, model: str, stride: int, rate: float, cache: Path) -> list:
    camera = load_config().camera(camera_id).model_copy(update={"stride": stride})
    info = sv.VideoInfo.from_video_path(str(video))
    path = cache_file(cache, video, model)
    total = int(np.load(path)["total"])
    blank = np.zeros((1, 1, 3), np.uint8)
    frames = (blank for _ in range(0, total, stride))
    with patch.object(pipeline, "ByteTrackTracker", lambda: ByteTrackTracker(frame_rate=rate)):
        return list(
            pipeline.count_frames(
                frames, info.fps, info.width, info.height, camera, Replay(path, stride)
            )
        )


def replay_all(video: Path, camera: str, cache: Path) -> None:
    fps = sv.VideoInfo.from_video_path(str(video)).fps
    results = []
    for model in sorted(p.stem.split(".", 1)[1] for p in cache.glob(f"{video.stem}.*.npz")):
        for stride in (1, 2):
            for label, rate in (("defaut_30", 30.0), ("reel", fps / stride)):
                events = replay(video, camera, model, stride, rate, cache)
                run = {"video": video.stem, "modele": model, "stride": stride, "frame_rate": rate}
                run |= {"reglage": label, "events": [e.__dict__ for e in events]}
                results.append(run)
                print(f"{video.stem} {model} stride {stride} {label} ({rate:.1f}) : {len(events)}")
    (cache / f"{video.stem}_rejeu.json").write_text(json.dumps(results, default=str, indent=1))


def latency(video: Path, device: str, count: int = 40) -> None:
    frames = list(islice(sv.get_video_frames_generator(str(video)), count + 5))
    for imgsz in (640, 1280):
        detector, times = YoloDetector("yolo26n.pt", imgsz, 0.25, device), []
        for frame in frames:
            start = time.perf_counter()
            detector.detect(frame)
            times.append((time.perf_counter() - start) * 1000)
        times = times[5:]  # chauffe
        print(
            f"yolo26n {video.stem} {device} {imgsz} px : "
            f"médiane {statistics.median(times):.1f} ms, "
            f"p95 {sorted(times)[int(0.95 * len(times)) - 1]:.1f} ms, n={len(times)}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["detecter", "rejouer", "latence"])
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--camera", default="demo-autoroute")
    parser.add_argument("--imgsz", type=int, default=1280)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--cache", type=Path, default=Path("runs/lot21"))
    args = parser.parse_args()
    if any(name in args.video.stem for name in FORBIDDEN):
        raise SystemExit(f"{args.video.name} est réservée au test : aucun réglage dessus")
    if args.action == "detecter":
        detect(args.video, args.imgsz, args.cache)
    elif args.action == "rejouer":
        replay_all(args.video, args.camera, args.cache)
    else:
        latency(args.video, args.device)


if __name__ == "__main__":
    main()
