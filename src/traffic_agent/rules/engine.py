"""Moteur de règles métier : détection d'anomalies sur les passages comptés (étape I-1).

Fonctions pures, sans base de données ni modèle :
- `wrong_way` : franchissement dans le sens inverse de `expected_direction` sur une ligne ;
- `congestion` : pic de débit sur une fenêtre glissante (`congestion_window_s`) ;
- `heavy_vehicle_surge` : pic de poids lourds (`truck`, `bus`) sur la fenêtre glissante ;
- `camera_silence` : aucun véhicule compté sur une vidéo d'au moins `silence_min_duration_s`.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from traffic_agent.config import CameraConfig
from traffic_agent.vision.counter import CrossingEvent

RuleType = Literal["wrong_way", "congestion", "heavy_vehicle_surge", "camera_silence"]
Severity = Literal["low", "medium", "high"]

RULE_TYPES: tuple[RuleType, ...] = (
    "wrong_way",
    "congestion",
    "heavy_vehicle_surge",
    "camera_silence",
)
SEVERITIES: tuple[Severity, ...] = ("low", "medium", "high")


@dataclass(frozen=True)
class DetectedIncident:
    """Anomalie détectée par une règle sur un flux de passages."""

    rule_type: RuleType
    severity: Severity
    video_time_s: float
    summary: str
    details: dict[str, Any]


def _check_wrong_way(
    events: Sequence[CrossingEvent], camera: CameraConfig
) -> list[DetectedIncident]:
    expected_by_line = {
        line.id: line.expected_direction
        for line in camera.lines
        if line.expected_direction is not None
    }
    if not expected_by_line:
        return []
    incidents: list[DetectedIncident] = []
    for event in events:
        expected = expected_by_line.get(event.line_id)
        if expected is not None and event.direction != expected:
            incidents.append(
                DetectedIncident(
                    rule_type="wrong_way",
                    severity="high",
                    video_time_s=event.video_time_s,
                    summary=(
                        f"Contre-sens sur la ligne « {event.line_id} » "
                        f"({event.class_name} #{event.track_id}, sens {event.direction} "
                        f"au lieu de {expected})"
                    ),
                    details={
                        "line_id": event.line_id,
                        "expected_direction": expected,
                        "actual_direction": event.direction,
                        "tracker_id": event.track_id,
                        "class_name": event.class_name,
                    },
                )
            )
    return incidents


def _check_sliding_window(
    events: Sequence[CrossingEvent],
    *,
    rule_type: Literal["congestion", "heavy_vehicle_surge"],
    window_s: float,
    threshold: int,
    label: str,
) -> list[DetectedIncident]:
    incidents: list[DetectedIncident] = []
    window: deque[CrossingEvent] = deque()
    cooldown_until = -1.0

    for event in events:
        t = event.video_time_s
        window.append(event)
        while window and t - window[0].video_time_s > window_s:
            window.popleft()
        if len(window) >= threshold and t >= cooldown_until:
            count = len(window)
            severity: Severity = (
                "high" if count >= int(threshold * 1.5) and threshold >= 2 else "medium"
            )
            incidents.append(
                DetectedIncident(
                    rule_type=rule_type,
                    severity=severity,
                    video_time_s=t,
                    summary=f"{label} : {count} passages en {window_s:g} s (seuil {threshold})",
                    details={
                        "count": count,
                        "threshold": threshold,
                        "window_s": window_s,
                        "window_start_s": round(window[0].video_time_s, 3),
                        "window_end_s": round(t, 3),
                    },
                )
            )
            cooldown_until = t + window_s
    return incidents


def evaluate_rules(
    events: Sequence[CrossingEvent],
    camera: CameraConfig,
    *,
    video_duration_s: float | None = None,
) -> list[DetectedIncident]:
    """Applique toutes les règles configurées de `camera` aux passages d'une vidéo."""
    ordered = sorted(events, key=lambda e: (e.video_time_s, e.track_id, e.line_id))
    incidents: list[DetectedIncident] = []
    incidents.extend(_check_wrong_way(ordered, camera))

    rules = camera.rules
    if rules.congestion_threshold is not None:
        incidents.extend(
            _check_sliding_window(
                ordered,
                rule_type="congestion",
                window_s=rules.congestion_window_s,
                threshold=rules.congestion_threshold,
                label="Pic de congestion",
            )
        )

    if rules.heavy_vehicle_threshold is not None:
        heavy_classes = set(rules.heavy_vehicle_classes)
        heavy_events = [e for e in ordered if e.class_name in heavy_classes]
        incidents.extend(
            _check_sliding_window(
                heavy_events,
                rule_type="heavy_vehicle_surge",
                window_s=rules.congestion_window_s,
                threshold=rules.heavy_vehicle_threshold,
                label="Pic de poids lourds",
            )
        )

    if (
        rules.silence_min_duration_s is not None
        and video_duration_s is not None
        and video_duration_s >= rules.silence_min_duration_s
        and len(ordered) == 0
    ):
        severity: Severity = (
            "medium" if video_duration_s >= 2 * rules.silence_min_duration_s else "low"
        )
        incidents.append(
            DetectedIncident(
                rule_type="camera_silence",
                severity=severity,
                video_time_s=0.0,
                summary=(
                    f"Aucun passage détecté sur {video_duration_s:.0f} s "
                    f"(seuil {rules.silence_min_duration_s:g} s)"
                ),
                details={
                    "video_duration_s": round(video_duration_s, 2),
                    "silence_min_duration_s": rules.silence_min_duration_s,
                },
            )
        )

    incidents.sort(key=lambda inc: (inc.video_time_s, inc.rule_type))
    return incidents
