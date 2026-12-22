"""Interface en ligne de commande : `traffic-agent count` et `traffic-agent extract`."""

import json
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
