"""Comptage manuel au clavier : fiche de passages, fiche de vérité terrain, page locale."""

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from traffic_agent.cli import app as cli
from traffic_agent.config import LineConfig
from traffic_agent.evaluation import load_ground_truth
from traffic_agent.manual_count.server import create_app
from traffic_agent.manual_count.sheet import CountSheet, SheetStore

LINES = {"arrive": "in", "part": "out"}
GEOMETRY = [
    LineConfig(id="arrive", x1=0.0, y1=0.75, x2=0.43, y2=0.75),
    LineConfig(id="part", x1=0.53, y1=0.64, x2=0.84, y2=0.64),
]
VIDEO_BYTES = bytes(range(256)) * 8


def sheet(**overrides: Any) -> CountSheet:
    values = {"video": "v.mp4", "camera_id": "cam", "counted_by": "Zakaria", "lines": LINES}
    return CountSheet.model_validate(values | overrides)


def store(folder: Path, **overrides: Any) -> SheetStore:
    return SheetStore.open(folder, sheet(**overrides))


# --- Fiche ---------------------------------------------------------------------------------


def test_totaux_par_ligne_et_par_classe_avec_zeros() -> None:
    s = sheet()
    for line, vehicle in [("arrive", "voiture"), ("arrive", "voiture"), ("part", "moto")]:
        s.add(line, vehicle, 1.0)
    counts = s.to_ground_truth().counts
    assert counts["arrive"] == {"in": {"voiture": 2, "moto": 0, "poids_lourd": 0, "velo": 0}}
    assert counts["part"] == {"out": {"voiture": 0, "moto": 1, "poids_lourd": 0, "velo": 0}}


def test_vehicule_sans_categorie_hors_totaux_mais_dans_les_notes() -> None:
    s = sheet(notes="Vu un autre comptage avant.")
    s.add("arrive", "autre", 73.04)
    truth = s.to_ground_truth()
    assert sum(truth.counts["arrive"]["in"].values()) == 0
    assert truth.notes == "Vu un autre comptage avant.\n73.0 s, arrive : hors catégorie, non compté"


def test_cas_douteux_compte_et_signale_dans_les_notes() -> None:
    s = sheet()
    passage = s.add("part", "moto", 42.5)
    s.toggle_doubtful(passage.id)
    truth = s.to_ground_truth()
    assert truth.counts["part"]["out"]["moto"] == 1
    assert truth.notes == "42.5 s, part : moto, douteux"
    s.toggle_doubtful(passage.id)
    assert s.to_ground_truth().notes == ""


def test_passage_retire_les_autres_restent() -> None:
    s = sheet()
    first = s.add("arrive", "voiture", 1.0)
    second = s.add("arrive", "moto", 2.0)
    s.remove(first.id)
    assert [p.id for p in s.passages] == [second.id]


def test_ligne_inconnue_refusee() -> None:
    with pytest.raises(KeyError, match="ailleurs"):
        sheet().add("ailleurs", "voiture", 1.0)


# --- Enregistrement ------------------------------------------------------------------------


def test_reprise_apres_fermeture(tmp_path: Path) -> None:
    with store(tmp_path).edit() as s:
        s.add("arrive", "voiture", 3.2)
    reopened = store(tmp_path)
    assert [(p.line_id, p.vehicle, p.time_s) for p in reopened.sheet.passages] == [
        ("arrive", "voiture", 3.2)
    ]


def test_fiche_ecrite_seulement_quand_toutes_les_lignes_sont_terminees(tmp_path: Path) -> None:
    st = store(tmp_path)
    with st.edit() as s:
        s.add("arrive", "voiture", 3.2)
        s.set_done("arrive", True)
    assert not st.truth_path.exists()  # comptage partiel : pas une vérité terrain
    with st.edit() as s:
        s.set_done("part", True)
    truth = load_ground_truth(st.truth_path)
    assert (truth.video, truth.camera_id, truth.counted_by) == ("v.mp4", "cam", "Zakaria")
    assert truth.counts["arrive"]["in"]["voiture"] == 1
    with st.edit() as s:
        s.set_done("part", False)
    assert not st.truth_path.exists()


def test_une_fiche_par_personne(tmp_path: Path) -> None:
    mine, other = store(tmp_path), store(tmp_path, counted_by="Élodie B.")
    assert mine.truth_path.name == "v_zakaria.yaml"
    assert other.truth_path.name == "v_elodie-b.yaml"


def test_nom_sans_lettre_refuse(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="nom"):
        store(tmp_path, counted_by=" ?! ")


def test_fiche_remplie_a_la_main_jamais_ecrasee(tmp_path: Path) -> None:
    (tmp_path / "v_zakaria.yaml").write_text("compté à la main", encoding="utf-8")
    with pytest.raises(FileExistsError, match="v_zakaria.yaml"):
        store(tmp_path)
    assert (tmp_path / "v_zakaria.yaml").read_text(encoding="utf-8") == "compté à la main"


def test_reprise_avec_d_autres_lignes_refusee(tmp_path: Path) -> None:
    with store(tmp_path).edit() as s:
        s.add("arrive", "voiture", 1.0)
    with pytest.raises(ValueError, match="autre configuration"):
        store(tmp_path, lines={"arrive": "out"})


# --- Page locale ---------------------------------------------------------------------------


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    video = tmp_path / "v_lignes.mp4"
    video.write_bytes(VIDEO_BYTES)
    app = create_app(store(tmp_path), video, fps=30.0, geometry=GEOMETRY)
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_page_et_etat_initial(client: TestClient) -> None:
    assert "<video" in client.get("/").text
    state = client.get("/api/state").json()
    assert state["fps"] == 30.0
    assert state["geometry"][0]["id"] == "arrive"
    assert state["sheet"]["passages"] == []


def test_ajouter_signaler_retirer_un_passage(client: TestClient, tmp_path: Path) -> None:
    body = {"line_id": "arrive", "vehicle": "moto", "time_s": 4.5}
    added = client.post("/api/passages", json=body).json()["sheet"]["passages"][0]
    assert (added["vehicle"], added["time_s"]) == ("moto", 4.5)
    saved = json.loads((tmp_path / "v_zakaria.passages.json").read_text(encoding="utf-8"))
    assert len(saved["passages"]) == 1  # déjà sur le disque
    url = f"/api/passages/{added['id']}"
    assert client.post(f"{url}/doubtful").json()["sheet"]["passages"][0]["doubtful"] is True
    assert client.delete(url).json()["sheet"]["passages"] == []


def test_terminer_et_noter(client: TestClient, tmp_path: Path) -> None:
    client.put("/api/notes", json={"notes": "nuit"})
    for line in LINES:
        state = client.put(f"/api/lines/{line}/done", json={"done": True}).json()
    assert state["truth_file"].endswith("v_zakaria.yaml")
    assert load_ground_truth(tmp_path / "v_zakaria.yaml").notes == "nuit"


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({"line_id": "ailleurs", "vehicle": "moto", "time_s": 1.0}, 404),
        ({"line_id": "arrive", "vehicle": "fusée", "time_s": 1.0}, 422),
        ({"line_id": "arrive", "vehicle": "moto", "time_s": -1.0}, 422),
    ],
)
def test_passage_invalide(client: TestClient, body: dict[str, Any], status: int) -> None:
    assert client.post("/api/passages", json=body).status_code == status


def test_passage_inexistant(client: TestClient) -> None:
    assert client.delete("/api/passages/99").status_code == 404


def test_video_lisible_par_morceaux(client: TestClient) -> None:
    # Sans réponse partielle, le navigateur ne peut pas se déplacer dans la vidéo.
    response = client.get("/video", headers={"Range": "bytes=10-19"})
    assert response.status_code == 206
    assert response.content == VIDEO_BYTES[10:20]


def test_autre_hote_refuse(client: TestClient) -> None:
    # Vidéo = donnée personnelle : un site ne doit pas pouvoir la lire via un nom de domaine
    # redirigé vers 127.0.0.1.
    assert client.get("/video", headers={"Host": "site.example"}).status_code == 400


# --- Commande ------------------------------------------------------------------------------


@pytest.fixture
def cli_args(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    config = tmp_path / "cameras.yaml"
    config.write_text(
        "cameras:\n  - id: cam\n    lines:\n"
        "      - {id: arrive, x1: 0, y1: 0.75, x2: 0.4, y2: 0.75}\n",
        encoding="utf-8",
    )
    video = tmp_path / "v_lignes.mp4"
    video.write_bytes(VIDEO_BYTES)
    monkeypatch.setattr("traffic_agent.manual_count.server.video_fps", lambda path: 30.0)
    return [
        "manual-count", "--video", str(video), "--camera", "cam", "--counted-by", "Zakaria",
        "--config", str(config), "--output-dir", str(tmp_path / "gt"), "--no-open",
    ]  # fmt: skip


def test_commande_sert_la_page_en_local(
    cli_args: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    served: dict[str, Any] = {}
    monkeypatch.setattr("uvicorn.run", lambda app, **kw: served.update(app=app, **kw))
    result = CliRunner().invoke(cli, [*cli_args, "--line", "arrive:in"])
    assert result.exit_code == 0, result.output
    assert served["host"] == "127.0.0.1"
    client = TestClient(served["app"], base_url="http://127.0.0.1:8765")
    state = client.get("/api/state").json()
    assert state["sheet"]["video"] == "v.mp4"  # la vidéo d'origine, sans « _lignes »
    assert state["sheet"]["lines"] == {"arrive": "in"}


@pytest.mark.parametrize("line", ["arrive", "arrive:haut", "ailleurs:in"])
def test_ligne_mal_ecrite_refusee(cli_args: list[str], line: str) -> None:
    result = CliRunner().invoke(cli, [*cli_args, "--line", line])
    assert result.exit_code == 2
    assert line in result.output
