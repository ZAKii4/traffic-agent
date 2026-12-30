"""Outils d'expérience (`training/`) : lecture des journaux et comparaison à une fiche humaine."""

import importlib.util
from pathlib import Path
from types import ModuleType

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


def test_parse_eval_leaves_out_unmeasured_class() -> None:
    log = (
        "class          precision    recall     mAP50  mAP50-95\n"
        "taxi               0.954     0.833     0.921     0.886\n"
        "velo             no example in the validation set: cannot be measured\n"
    )
    assert load("mlflow_import").parse_eval(log, "val") == {
        "val/taxi/precision": 0.954,
        "val/taxi/recall": 0.833,
        "val/taxi/mAP50": 0.921,
        "val/taxi/mAP50_95": 0.886,
    }


def test_compare_counts_missed_extra_and_wrong_class() -> None:
    result = load("evaluer_rejeu").compare(
        [event(10.1, "car"), event(20.1, "truck"), event(50.0, "car")],
        [passage(10.0, "voiture"), passage(20.0, "voiture"), passage(30.0, "moto")],
    )
    assert result == {
        "humain": 3,
        "compte": 3,
        "trouves": 2,
        "bonne_classe": 1,
        "manques": 1,
        "en_trop": 1,
    }


def test_compare_ignores_tricycle_and_wrong_way() -> None:
    result = load("evaluer_rejeu").compare(
        [event(5.1, "motorcycle"), event(40.0, "car", direction="out")],
        [passage(5.0, "autre")],
    )
    assert result["humain"] == result["compte"] == result["en_trop"] == 0


def test_compare_applies_typing_delay_of_outgoing_line() -> None:
    compare = load("evaluer_rejeu").compare
    truth = [passage(10.0, "voiture", "s_eloigne")]
    assert compare([event(11.8, "car", "s_eloigne", "out")], truth)["trouves"] == 1
    assert compare([event(12.0, "car", "s_eloigne", "out")], truth)["trouves"] == 0


@pytest.mark.parametrize("name", ["evaluer_rejeu", "suivi_experiences"])
def test_official_video_is_refused(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    args = {
        "evaluer_rejeu": ["--rejeu", "x.json", "--fiche", "maroc_02_zakaria.passages.json"],
        "suivi_experiences": ["rejouer", "--video", "maroc_02.mp4"],
    }
    monkeypatch.setattr("sys.argv", [name, *args[name]])
    with pytest.raises(SystemExit, match="réservée au test"):
        load(name).main()
