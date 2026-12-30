"""Marquage des taxis : seulement les « voiture » d'une fiche terminée, sans la modifier."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from traffic_agent.cli import app as cli
from traffic_agent.config import LineConfig
from traffic_agent.manual_count.sheet import CountSheet, SheetStore
from traffic_agent.manual_count.taxis import TaxiStore, create_taxi_app

GEOMETRY = [LineConfig(id="arrive", x1=0.0, y1=0.75, x2=0.43, y2=0.75)]
PASSAGES = [("moto", 1.0), ("voiture", 9.0), ("voiture", 2.0), ("autre", 3.0)]


def counted(folder: Path, name: str = "Zakaria", done: bool = True) -> Path:
    sheet = CountSheet(video="v.mp4", camera_id="cam", counted_by=name, lines={"arrive": "in"})
    store = SheetStore.open(folder, sheet)
    with store.edit() as s:
        for vehicle, time_s in PASSAGES:
            s.add("arrive", vehicle, time_s)  # type: ignore[arg-type]
        s.set_done("arrive", done)
    return store.passages_path


def test_seulement_les_voitures_dans_l_ordre_de_la_video(tmp_path: Path) -> None:
    counted(tmp_path)
    store = TaxiStore.open(tmp_path, "v.mp4", "Zakaria")
    assert [(p.id, p.time_s) for p in store.cars] == [(3, 2.0), (2, 9.0)]


def test_fiche_d_origine_intacte_et_copiee(tmp_path: Path) -> None:
    path = counted(tmp_path)
    before = path.read_bytes()
    store = TaxiStore.open(tmp_path, "v.mp4", "Zakaria")
    store.mark(3, "taxi")
    assert path.read_bytes() == before
    copy = tmp_path / "origine" / "v_zakaria.passages.json"
    assert copy.read_bytes() == before
    assert (tmp_path / "origine" / "v_zakaria.yaml").exists()


def test_copie_d_origine_jamais_remplacee(tmp_path: Path) -> None:
    path = counted(tmp_path)
    TaxiStore.open(tmp_path, "v.mp4", "Zakaria")
    copy = tmp_path / "origine" / "v_zakaria.passages.json"
    first = copy.read_bytes()
    sheet = CountSheet.model_validate_json(path.read_text(encoding="utf-8"))
    sheet.remove(1)
    path.write_text(sheet.model_dump_json(), encoding="utf-8")
    TaxiStore.open(tmp_path, "v.mp4", "Zakaria")
    assert copy.read_bytes() == first


def test_reprise_et_changement_d_avis(tmp_path: Path) -> None:
    counted(tmp_path)
    store = TaxiStore.open(tmp_path, "v.mp4", "Zakaria")
    store.mark(3, "taxi")
    store.mark(3, "douteux")
    assert TaxiStore.open(tmp_path, "v.mp4", "Zakaria").marks == {3: "douteux"}
    saved = json.loads((tmp_path / "v_zakaria.taxis.json").read_text(encoding="utf-8"))
    assert saved["marks"] == {"3": "douteux"}
    assert (saved["video"], saved["counted_by"]) == ("v.mp4", "Zakaria")


def test_marque_d_un_passage_supprime_ou_deplace_oubliee(tmp_path: Path) -> None:
    # La fiche a été corrigée entre-temps : une réponse ne doit pas passer à un autre véhicule.
    path = counted(tmp_path)
    store = TaxiStore.open(tmp_path, "v.mp4", "Zakaria")
    store.mark(3, "taxi")
    store.mark(2, "voiture")
    sheet = CountSheet.model_validate_json(path.read_text(encoding="utf-8"))
    sheet.remove(3)
    next(p for p in sheet.passages if p.id == 2).time_s = 12.0
    path.write_text(sheet.model_dump_json(), encoding="utf-8")
    assert TaxiStore.open(tmp_path, "v.mp4", "Zakaria").marks == {}


def test_moto_non_marquable(tmp_path: Path) -> None:
    counted(tmp_path)
    with pytest.raises(KeyError):
        TaxiStore.open(tmp_path, "v.mp4", "Zakaria").mark(1, "taxi")


def test_comptage_non_termine_refuse(tmp_path: Path) -> None:
    counted(tmp_path, done=False)
    with pytest.raises(ValueError, match="terminé"):
        TaxiStore.open(tmp_path, "v.mp4", "Zakaria")


def test_chacun_ne_voit_que_sa_fiche(tmp_path: Path) -> None:
    counted(tmp_path)
    with pytest.raises(FileNotFoundError, match="v_malak"):
        TaxiStore.open(tmp_path, "v.mp4", "Malak")
    counted(tmp_path, "Malak")
    TaxiStore.open(tmp_path, "v.mp4", "Zakaria").mark(3, "taxi")
    video = tmp_path / "v_lignes.mp4"
    video.write_bytes(b"0123456789")
    store = TaxiStore.open(tmp_path, "v.mp4", "Malak")
    client = TestClient(create_taxi_app(store, video, 30.0, GEOMETRY), base_url="http://127.0.0.1")
    text = client.get("/api/state").text
    assert "Zakaria" not in text and '"taxi"' not in text


def test_page_et_reponses(tmp_path: Path) -> None:
    counted(tmp_path)
    video = tmp_path / "v_lignes.mp4"
    video.write_bytes(b"0123456789")
    store = TaxiStore.open(tmp_path, "v.mp4", "Zakaria")
    client = TestClient(create_taxi_app(store, video, 30.0, GEOMETRY), base_url="http://127.0.0.1")
    assert "<video" in client.get("/").text
    assert [p["id"] for p in client.get("/api/state").json()["cars"]] == [3, 2]
    state: dict[str, Any] = client.put("/api/marks/3", json={"mark": "taxi"}).json()
    assert state["marks"] == {"3": "taxi"}
    assert client.put("/api/marks/1", json={"mark": "taxi"}).status_code == 404
    assert client.put("/api/marks/3", json={"mark": "bus"}).status_code == 422
    assert client.get("/video", headers={"Range": "bytes=2-4"}).content == b"234"
    assert client.get("/video", headers={"Host": "site.example"}).status_code == 400


def test_commande_mark_taxis(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    counted(tmp_path / "gt")
    config = tmp_path / "cameras.yaml"
    config.write_text(
        "cameras:\n  - id: cam\n    lines:\n"
        "      - {id: arrive, x1: 0, y1: 0.75, x2: 0.4, y2: 0.75}\n",
        encoding="utf-8",
    )
    video = tmp_path / "v_lignes.mp4"
    video.write_bytes(b"0123456789")
    served: dict[str, Any] = {}
    monkeypatch.setattr("traffic_agent.manual_count.server.video_fps", lambda path: 30.0)
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: served.update(app=app, **kw))
    args = ["mark-taxis", "--video", str(video), "--config", str(config), "--no-open"]
    args += ["--output-dir", str(tmp_path / "gt"), "--counted-by"]
    result = CliRunner().invoke(cli, [*args, "Zakaria"])
    assert result.exit_code == 0, result.output
    assert served["host"] == "127.0.0.1"
    missing = CliRunner().invoke(cli, [*args, "Malak"])
    assert missing.exit_code == 1
    assert "v_malak" in missing.output
