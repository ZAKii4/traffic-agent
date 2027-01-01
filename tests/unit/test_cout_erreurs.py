"""Coût des faux positifs et des faux négatifs (`training/cout_erreurs.py`)."""

import importlib.util
from pathlib import Path
from types import ModuleType

import numpy as np
import pytest

TRAINING = Path(__file__).resolve().parents[2] / "training"


def load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, TRAINING / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def event(time_s: float, class_name: str, line: str = "vers_camera", direction: str = "in") -> dict:
    return {
        "video_time_s": time_s,
        "class_name": class_name,
        "line_id": line,
        "direction": direction,
    }


def passage(time_s: float, vehicle: str, line: str = "vers_camera") -> dict:
    return {"time_s": time_s, "vehicle": vehicle, "line_id": line}


couts = load("cout_erreurs")


def test_cost_weights_both_errors() -> None:
    assert couts.cost(fn=10, fp=4, miss_cost=3, false_cost=1) == 34


def test_theoretical_threshold_matches_course_example() -> None:
    assert couts.theoretical_threshold(10_000, 1_500) == pytest.approx(0.130, abs=1e-3)


def test_cheapest_threshold_depends_on_error_prices() -> None:
    rows = [
        {"seuil": 0.1, "fn": 2, "fp": 20},
        {"seuil": 0.5, "fn": 8, "fp": 1},
    ]
    assert couts.cheapest(rows, miss_cost=1, false_cost=1)["seuil"] == 0.5
    assert couts.cheapest(rows, miss_cost=10, false_cost=1)["seuil"] == 0.1


def test_equal_cost_keeps_highest_threshold() -> None:
    rows = [{"seuil": 0.2, "fn": 1, "fp": 1}, {"seuil": 0.4, "fn": 1, "fp": 1}]
    assert couts.cheapest(rows, 1, 1)["seuil"] == 0.4


def test_class_errors_count_wrong_class_on_both_sides() -> None:
    """Un camion compté « voiture » est un FN pour poids lourd et un FP pour voiture."""
    result = couts.class_errors(
        [event(10.1, "car"), event(20.1, "car"), event(50.0, "motorcycle")],
        [passage(10.0, "poids_lourd"), passage(20.0, "voiture"), passage(30.0, "moto")],
    )
    assert result["poids_lourd"] == {"vp": 0, "fn": 1, "fp": 0}
    assert result["voiture"] == {"vp": 1, "fn": 0, "fp": 1}
    assert result["moto"] == {"vp": 0, "fn": 1, "fp": 1}


def test_scores_without_any_detection_are_zero() -> None:
    assert couts.scores(vp=0, fn=3, fp=0) == {"rappel": 0.0, "precision": 0.0, "f1": 0.0}


def test_threshold_keeps_only_confident_detections() -> None:
    data = {
        "frame": np.array([0, 0]),
        "conf": np.array([0.2, 0.6]),
        "cls": np.array([2, 2]),
        "xyxy": np.zeros((2, 4)),
    }
    assert couts.above(data, 0.5)["conf"].tolist() == [0.6]
