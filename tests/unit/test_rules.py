"""Tests unitaires du moteur de règles métier (sans base ni modèle)."""

from traffic_agent.config import CameraConfig, LineConfig, RulesConfig
from traffic_agent.rules import evaluate_rules
from traffic_agent.vision.counter import CrossingEvent


def make_camera(
    *,
    expected_in: str | None = "in",
    rules: RulesConfig | None = None,
) -> CameraConfig:
    return CameraConfig(
        id="cam-test",
        lines=[
            LineConfig(
                id="vers_camera",
                x1=0.0,
                y1=0.7,
                x2=0.5,
                y2=0.7,
                expected_direction=expected_in,  # type: ignore[arg-type]
            ),
            LineConfig(id="libre", x1=0.5, y1=0.5, x2=1.0, y2=0.5),
        ],
        rules=rules or RulesConfig(),
    )


def ev(
    t: float,
    *,
    line_id: str = "vers_camera",
    direction: str = "in",
    class_name: str = "car",
    track_id: int = 1,
) -> CrossingEvent:
    return CrossingEvent("cam-test", line_id, track_id, class_name, direction, t)


def test_aucune_regle_configuree_ne_produit_rien() -> None:
    cam = make_camera(expected_in=None, rules=RulesConfig())
    assert evaluate_rules([ev(1.0), ev(2.0)], cam, video_duration_s=120.0) == []


def test_contre_sens_detecte_sur_ligne_orientee() -> None:
    cam = make_camera(expected_in="in")
    events = [
        ev(1.0, direction="in", track_id=1),
        ev(3.5, direction="out", class_name="motorcycle", track_id=2),
        ev(4.0, line_id="libre", direction="out", track_id=3),  # ligne sans sens imposé
    ]
    incidents = evaluate_rules(events, cam)
    assert len(incidents) == 1
    inc = incidents[0]
    assert inc.rule_type == "wrong_way"
    assert inc.severity == "high"
    assert inc.video_time_s == 3.5
    assert inc.details["tracker_id"] == 2
    assert inc.details["actual_direction"] == "out"


def test_congestion_fenetre_glissante_et_cooldown() -> None:
    cam = make_camera(rules=RulesConfig(congestion_window_s=10.0, congestion_threshold=3))
    events = [
        ev(1.0, track_id=1),
        ev(2.0, track_id=2),
        ev(3.0, track_id=3),  # 1er pic à t=3s (cooldown jusqu'à 13s)
        ev(4.0, track_id=4),  # ignoré par le cooldown
        ev(20.0, track_id=5),
        ev(21.0, track_id=6),
        ev(22.0, track_id=7),  # 2e pic à t=22s
    ]
    incidents = evaluate_rules(events, cam)
    assert [i.rule_type for i in incidents] == ["congestion", "congestion"]
    assert [i.video_time_s for i in incidents] == [3.0, 22.0]
    assert incidents[0].severity == "medium"


def test_pic_poids_lourds_filtre_les_voitures() -> None:
    cam = make_camera(rules=RulesConfig(congestion_window_s=30.0, heavy_vehicle_threshold=2))
    events = [
        ev(1.0, class_name="car", track_id=1),
        ev(2.0, class_name="car", track_id=2),
        ev(5.0, class_name="truck", track_id=3),
        ev(10.0, class_name="bus", track_id=4),
    ]
    incidents = evaluate_rules(events, cam)
    assert len(incidents) == 1
    assert incidents[0].rule_type == "heavy_vehicle_surge"
    assert incidents[0].details["count"] == 2


def test_silence_camera_selon_duree() -> None:
    cam = make_camera(rules=RulesConfig(silence_min_duration_s=60.0))
    # Trop courte -> pas d'alerte
    assert evaluate_rules([], cam, video_duration_s=30.0) == []
    # Au moins un passage -> pas d'alerte
    assert evaluate_rules([ev(5.0)], cam, video_duration_s=90.0) == []
    # 0 passage sur >= 60s -> alerte low
    low = evaluate_rules([], cam, video_duration_s=60.0)
    assert len(low) == 1 and low[0].rule_type == "camera_silence" and low[0].severity == "low"
    # 0 passage sur >= 120s -> alerte medium
    med = evaluate_rules([], cam, video_duration_s=130.0)
    assert len(med) == 1 and med[0].severity == "medium"
