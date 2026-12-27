"""Interface en ligne de commande : `count`, `extract`, `review-video`, `evaluate` et `ui`."""

import json
import os
import subprocess
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import typer

from traffic_agent.config import load_config
from traffic_agent.settings import DetectorSettings, PrivacySettings

app = typer.Typer(help="Agent de surveillance routière : comptage de véhicules.")


@app.callback()
def main() -> None:
    """Point d'entrée (sous-commandes ci-dessous)."""


@app.command()
def count(
    video: Annotated[Path, typer.Option(exists=True, help="Fichier vidéo à analyser")],
    camera: Annotated[str, typer.Option(help="Identifiant de caméra dans la configuration")],
    config: Annotated[Path, typer.Option(exists=True)] = Path("configs/cameras.yaml"),
    out: Annotated[Path, typer.Option(help="Un événement JSON par ligne")] = Path(
        "runs/events.jsonl"
    ),
    weights: Annotated[
        str | None,
        typer.Option(help="Poids du modèle de détection (prioritaire sur TA_MODEL_WEIGHTS)"),
    ] = None,
) -> None:
    """Compte les véhicules qui franchissent les lignes de la caméra choisie."""
    from traffic_agent.vision.detector import build_detector
    from traffic_agent.vision.pipeline import count_video

    camera_config = load_config(config).camera(camera)
    settings = DetectorSettings()
    if weights is not None:
        settings = settings.model_copy(update={"model_weights": weights})
    detector = build_detector(settings)
    out.parent.mkdir(parents=True, exist_ok=True)
    totals: Counter[tuple[str, str, str]] = Counter()
    with out.open("w", encoding="utf-8") as f:
        for event in count_video(str(video), camera_config, detector):
            f.write(json.dumps(asdict(event), ensure_ascii=False) + "\n")
            totals[(event.line_id, event.direction, event.class_name)] += 1
            typer.echo(
                f"{event.video_time_s:6.1f} s  {event.line_id:12s} "
                f"{event.direction:3s}  #{event.track_id:<4d} {event.class_name}"
            )
    typer.echo("\nLigne         Sens  Classe      Nombre")
    for (line_id, direction, class_name), n in sorted(totals.items()):
        typer.echo(f"{line_id:13s} {direction:5s} {class_name:11s} {n:6d}")
    typer.echo(f"\nTotal : {sum(totals.values())} franchissements -> {out}")


VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".avi"}


@app.command()
def extract(
    video: Annotated[
        list[Path] | None, typer.Option(exists=True, help="Vidéo à traiter (répétable)")
    ] = None,
    input_dir: Annotated[
        Path | None, typer.Option(exists=True, file_okay=False, help="Traite toutes ses vidéos")
    ] = None,
    output: Annotated[Path, typer.Option(help="Un sous-dossier par vidéo")] = Path("data/frames"),
    every: Annotated[float, typer.Option(min=0.01, help="Une image toutes les N secondes")] = 2.0,
    dup_threshold: Annotated[
        float, typer.Option(min=0, help="Écart moyen (0-255) sous lequel une image est un doublon")
    ] = 3.0,
    preview: Annotated[bool, typer.Option(help="Planche d'aperçu par vidéo")] = True,
) -> None:
    """Extrait des images floutées (visages, plaques) pour l'annotation.

    Gardez les vidéos de test dans un dossier de sortie séparé (ex. data/frames_test) :
    elles ne doivent jamais servir à l'entraînement.
    """
    from traffic_agent.dataset import extract as extract_module
    from traffic_agent.dataset.preview import contact_sheet
    from traffic_agent.privacy import anonymizer as anonymizer_module
    from traffic_agent.vision import detector as detector_module

    paths = list(video or [])
    if input_dir is not None:
        paths += sorted(p for p in input_dir.iterdir() if p.suffix.lower() in VIDEO_SUFFIXES)
    if not paths:
        raise typer.BadParameter("Donnez --video ou --input-dir (avec au moins une vidéo)")

    privacy = PrivacySettings()
    missing = [w for w in (privacy.face_weights, privacy.plate_weights) if not Path(w).is_file()]
    if missing:
        typer.echo(f"Poids de floutage absents : {', '.join(missing)}. Lancez `make models`.")
        raise typer.Exit(code=1)

    vehicle_detector = detector_module.build_detector(DetectorSettings())
    anonymizer = anonymizer_module.build_anonymizer(privacy, vehicle_detector)
    total = 0
    for path in paths:
        fps, frames = extract_module.read_video_frames(path, every)
        out_dir = output / path.stem
        extracted = extract_module.extract_frames(
            frames, fps, path.stem, out_dir, anonymizer, dup_threshold=dup_threshold
        )
        total += len(extracted)
        zones = sum(f.report.total for f in extracted)
        typer.echo(f"{path.stem:20s} {len(extracted):5d} images  {zones:6d} zones floutées")
        if preview and extracted:
            step = max(1, len(extracted) // 12)
            contact_sheet([f.path for f in extracted[::step][:12]], out_dir / "apercu.jpg")
    typer.echo(f"\nTotal : {total} images -> {output}")


@app.command("review-video")
def review_video(
    video: Annotated[Path, typer.Option(exists=True, help="Vidéo à relire")],
    camera: Annotated[str, typer.Option(help="Caméra dont on trace les lignes")],
    output: Annotated[Path, typer.Option(help="Vidéo H.264 produite")],
    config: Annotated[Path, typer.Option(exists=True)] = Path("configs/cameras.yaml"),
) -> None:
    """Vidéo de relecture pour compter à la main : lignes et temps tracés, aucune détection."""
    from traffic_agent.review import review_frames, write_review_video

    camera_config = load_config(config).camera(camera)
    fps, frames = review_frames(video, camera_config.lines)
    count = write_review_video(frames, fps, output)
    typer.echo(f"{count} images ({count / fps:.1f} s) -> {output}")


@app.command()
def evaluate(
    events: Annotated[Path, typer.Option(exists=True, help="Passages (JSONL de `count`)")],
    truth: Annotated[Path, typer.Option(exists=True, help="Vérité terrain (YAML)")],
    out: Annotated[Path | None, typer.Option(help="Rapport JSON (facultatif)")] = None,
) -> None:
    """Compare les passages comptés à la vérité terrain : écarts par ligne, sens et classe."""
    from traffic_agent.evaluation import evaluate as run_evaluation
    from traffic_agent.evaluation import load_events, load_ground_truth

    report = run_evaluation(load_events(events), load_ground_truth(truth))
    typer.echo("Ligne         Sens  Réel  Compté  Écart   Réel par classe / compté par classe")
    for c in report.cells:
        typer.echo(
            f"{c.line_id:13s} {c.direction:5s} {c.truth:4d}  {c.counted:6d}  {c.error:+5d}   "
            f"{c.truth_by_group} / {c.counted_by_group}"
        )
    relative = "n/a" if report.relative_error is None else f"{report.relative_error:.1%}"
    typer.echo(
        f"\nRéel {report.truth_total}, compté {report.counted_total} "
        f"(écart net {report.net_error:+d})"
    )
    typer.echo(
        f"Erreur absolue {report.absolute_error} ({relative.replace('%', ' %')}), "
        f"MAE {report.mae:.2f} par ligne et sens ; erreurs de classe {report.class_absolute_error}"
    )
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")


@app.command()
def ui(
    host: Annotated[str, typer.Option(help="Adresse d'écoute de l'interface")] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535, help="Port d'écoute")] = 8501,
    api_url: Annotated[
        str | None,
        typer.Option(help="URL de l'API FastAPI (prioritaire sur TA_API_URL)"),
    ] = None,
) -> None:
    """Lance l'interface web Streamlit (fonctionne en local comme dans Docker)."""
    app_path = Path(__file__).resolve().parent / "ui" / "app.py"
    env = os.environ.copy()
    if api_url is not None:
        env["TA_API_URL"] = api_url
    command = [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(app_path),
        "--server.address",
        host,
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--browser.gatherUsageStats",
        "false",
    ]
    result = subprocess.run(command, env=env, check=False)
    if result.returncode != 0:
        raise typer.Exit(code=result.returncode)


@app.command("ingest-law")
def ingest_law(
    corpus: Annotated[
        Path, typer.Option(exists=True, help="Fichier YAML du corpus réglementaire")
    ] = Path("configs/moroccan_traffic_law.yaml"),
) -> None:
    """Vectorise et indexe le corpus juridique marocain dans PostgreSQL (pgvector)."""
    from traffic_agent.agent import build_embedder, ingest_law_corpus, load_law_corpus
    from traffic_agent.settings import AgentSettings, DatabaseSettings
    from traffic_agent.storage.db import build_engine, build_session_factory

    articles = load_law_corpus(corpus)
    embedder = build_embedder(AgentSettings())
    engine = build_engine(DatabaseSettings().database_url)
    try:
        sessions = build_session_factory(engine)
        with sessions() as session:
            count = ingest_law_corpus(session, articles, embedder)
    finally:
        engine.dispose()
    typer.echo(f"{count} articles indexés dans law_chunks depuis {corpus}")
