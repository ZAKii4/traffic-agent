"""Relie détection, suivi et comptage, et produit un flux d'événements de franchissement."""

from collections.abc import Callable, Iterable, Iterator
from contextlib import closing

import numpy as np
import supervision as sv
from trackers import ByteTrackTracker

from traffic_agent.config import CameraConfig
from traffic_agent.vision.counter import CrossingEvent, LineCounter
from traffic_agent.vision.detections import class_ids, keep_classes, select
from traffic_agent.vision.detector import DetectorLike


def count_frames(
    frames: Iterable[np.ndarray],
    fps: float,
    width: int,
    height: int,
    camera: CameraConfig,
    detector: DetectorLike,
) -> Iterator[CrossingEvent]:
    """Compte les franchissements sur une suite d'images (déjà échantillonnée selon le stride)."""
    tracker = ByteTrackTracker()
    counters = [
        LineCounter(camera.id, line.id, line.to_pixels(width, height)) for line in camera.lines
    ]
    for i, frame in enumerate(frames):
        detections = detector.detect(frame)
        detections = keep_classes(detections, camera.classes)
        detections = tracker.update(detections)
        if detections.tracker_id is None or len(detections) == 0:
            continue
        detections = select(detections, detections.tracker_id != -1)  # suivis non confirmés
        track_ids = detections.tracker_id
        if track_ids is None or len(detections) == 0:
            continue
        anchors = detections.get_anchors_coordinates(sv.Position.BOTTOM_CENTER)
        video_time_s = i * camera.stride / fps
        for (x, y), track_id, class_id in zip(
            anchors, track_ids, class_ids(detections), strict=True
        ):
            for counter in counters:
                event = counter.update(
                    int(track_id), detector.names[int(class_id)], float(x), float(y), video_time_s
                )
                if event is not None:
                    yield event


def count_video(
    video_path: str,
    camera: CameraConfig,
    detector: DetectorLike,
    on_frame: Callable[[int], None] | None = None,
) -> Iterator[CrossingEvent]:
    """Compte les franchissements dans un fichier vidéo (même code pour la CLI et l'API).

    `on_frame(n)` est appelé après chaque image traitée, n étant le nombre d'images traitées.
    """
    info = sv.VideoInfo.from_video_path(video_path)
    raw_frames = sv.get_video_frames_generator(video_path, stride=camera.stride)
    with closing(raw_frames):
        frames: Iterable[np.ndarray] = raw_frames
        if on_frame is not None:
            frames = _report_progress(frames, on_frame)
        yield from count_frames(frames, info.fps, info.width, info.height, camera, detector)


def _report_progress(
    frames: Iterable[np.ndarray], on_frame: Callable[[int], None]
) -> Iterator[np.ndarray]:
    for processed, frame in enumerate(frames, start=1):
        yield frame  # reprend ici quand l'image précédente a été traitée
        on_frame(processed)
