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


def test_parse_latency_reads_both_detectors() -> None:
    log = (
        "yolo26n vehicles cpu 640 px : médiane 41.2 ms, p95 50.0 ms, n=40\n"
        "bruit\n"
        "rfdetr-nano vehicles mps : médiane 88.8 ms, p95 99.9 ms, n=40\n"
    )
    runs = load("mlflow_import").parse_latency(log)
    assert [name for name, _ in runs] == ["yolo26n-640 vehicles cpu", "rfdetr-nano vehicles mps"]
    assert runs[0][1]["metrics"] == {"latence_mediane_ms": 41.2, "latence_p95_ms": 50.0}
    assert runs[0][1]["params"] == {"modele": "yolo26n-640", "video": "vehicles", "device": "cpu"}


def test_replay_runs_keep_settings_and_raw_counts(tmp_path: Path) -> None:
    (tmp_path / "maroc_01_mesures.json").write_text(
        '[{"modele": "yolo26n-640", "stride": 2, "frame_rate": 15.0, "humain": 117, "trouves": 90}]'
    )
    runs = load("mlflow_import").replay_runs(tmp_path)
    assert runs[0][0] == "maroc_01 yolo26n-640 stride 2 frame_rate 15"
    assert runs[0][1]["metrics"] == {"humain": 117.0, "trouves": 90.0}
    assert runs[0][1]["params"]["stride"] == 2
