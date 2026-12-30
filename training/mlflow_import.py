"""Enregistre dans MLflow (local) les essais de fine-tuning et les comptages déjà faits.

Rien n'est recalculé : chaque valeur vient d'un fichier de résultats, cité dans le tag `preuve`.
Relancer la commande ne crée pas de doublon.

    uv run --group ml python training/mlflow_import.py --kit ~/Downloads/finetune_kit
    uv run --group ml mlflow ui --backend-store-uri sqlite:///runs/mlflow.db
"""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml

CLASSES = ("car", "taxi", "moto", "poids_lourd", "velo", "ALL")
METRICS = ("precision", "recall", "mAP50", "mAP50_95")
# essai -> (dossier Ultralytics, journal de val, journal test_ailleurs, rôle)
TRAININGS = {
    "starter": (None, "eval_starter_mps.log", None, "point de départ, fine-tuné sur night01"),
    "A": ("A_nuit", "eval_A.log", "test_ailleurs_A.log", "night01 seule"),
    "M1": ("M1", "eval_M1.log", None, "night01 + Wikimedia + Kaggle ; écarté"),
    "B": ("B_mix", "eval_B_mix.log", "test_ailleurs_final.log", "night01 + L-VAD ; officiel"),
    "C": ("C", "eval_C.log", None, "night01 + 2 lots L-VAD + Kaggle ; écarté"),
    "production": (
        "production",
        None,
        "test_ailleurs_production.log",
        "a vu night02 : aucun score",
    ),
}
COUNTS = ("final", "starter", "yolo11s_origine", "yolo26n_640", "yolo26n_1280")
PARAMS = ("model", "epochs", "imgsz", "batch", "freeze", "patience", "seed", "cos_lr", "hsv_h")


def parse_eval(text: str, prefix: str) -> dict[str, float]:
    """Lit le tableau par classe des journaux d'évaluation ; une classe non mesurée est absente."""
    found = {}
    for line in text.splitlines():
        cells = line.split()
        if len(cells) == 5 and cells[0] in CLASSES and re.fullmatch(r"[\d.]+", cells[1]):
            for name, value in zip(METRICS, cells[1:], strict=True):
                found[f"{prefix}/{cells[0]}/{name}"] = float(value)
    return found


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def training_run(kit: Path, name: str) -> dict[str, Any]:
    folder, val_log, elsewhere_log, role = TRAININGS[name]
    metrics: dict[str, float] = {}
    params: dict[str, Any] = {}
    proofs = []
    curves: list[dict[str, float]] = []
    weights = kit / "weights/starter_best.pt"
    for log, prefix in ((val_log, "val"), (elsewhere_log, "test_ailleurs")):
        if log:
            metrics |= parse_eval((kit / "logs" / log).read_text(encoding="utf-8"), prefix)
            proofs.append(f"logs/{log}")
    if folder:
        run = kit / "runs" / folder
        args = yaml.safe_load((run / "args.yaml").read_text(encoding="utf-8"))
        params = {k: args[k] for k in PARAMS if k in args}
        params["model"] = Path(str(params["model"])).name
        with open(run / "results.csv", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle, skipinitialspace=True))
        curves = [{k.replace("(B)", ""): float(v) for k, v in r.items() if v} for r in rows]
        metrics |= {"epochs_faites": len(rows), "duree_s": float(rows[-1]["time"])}
        weights = run / "weights/best.pt"
        proofs.append(f"runs/{folder}/results.csv")
    tags = {"role": role, "preuve": ", ".join(proofs), "poids_sha256": sha256(weights)}
    if val_log:
        tags["attention"] = "val = 30 images, optimiste ; elle a aussi choisi l'epoch"
    return {"params": params, "metrics": metrics, "tags": tags, "curves": curves}


def count_run(kit: Path, name: str) -> dict[str, Any]:
    path = kit / "counts/night02" / name / "comparaison.json"
    total = json.loads(path.read_text(encoding="utf-8"))["total"]
    keys = ("humain", "compte", "trouves", "bonne_classe", "manques", "en_trop")
    metrics = {k: float(total[k]) for k in keys}
    metrics["rappel"] = metrics["trouves"] / metrics["humain"]
    tags = {
        "preuve": f"counts/night02/{name}/comparaison.json",
        "usage": "test officiel 30/12/2026",
    }
    if name == "yolo11s_origine":
        tags["usage"] = "témoin ajouté après le test officiel, ne sert à aucun choix"
    return {"params": {"video": "maroc_02"}, "metrics": metrics, "tags": tags, "curves": []}


def parse_latency(text: str) -> list[tuple[str, dict[str, Any]]]:
    """Une mesure par ligne « modèle vidéo processeur [taille px] : médiane …, p95 … »."""
    pattern = r"^(\S+) (\S+) (cpu|mps)(?: (\d+) px)? : médiane ([\d.]+) ms, p95 ([\d.]+) ms"
    runs = []
    for model, video, device, size, median, p95 in re.findall(pattern, text, re.MULTILINE):
        model = f"{model}-{size}" if size else model
        run = {
            "params": {"modele": model, "video": video, "device": device},
            "metrics": {"latence_mediane_ms": float(median), "latence_p95_ms": float(p95)},
            "tags": {"preuve": "lot21/logs/latence.log"},
            "curves": [],
        }
        runs.append((f"{model} {video} {device}", run))
    return runs


def replay_runs(cache: Path) -> list[tuple[str, dict[str, Any]]]:
    """Comptages rejoués et comparés à une fiche humaine (`evaluer_rejeu.py --sortie`)."""
    settings, runs = ("modele", "stride", "frame_rate"), []
    for path in sorted(cache.glob("*_mesures.json")):
        video = path.stem.removesuffix("_mesures")
        for row in json.loads(path.read_text(encoding="utf-8")):
            name = f"{video} {row['modele']} stride {row['stride']}"
            run = {
                "params": {"video": video, **{k: row[k] for k in settings}},
                "metrics": {k: float(v) for k, v in row.items() if k not in settings},
                "tags": {"preuve": f"{cache}/{path.name}"},
                "curves": [],
            }
            runs.append((f"{name} frame_rate {row['frame_rate']:g}", run))
    return runs


def record(experiment: str, name: str, run: dict[str, Any]) -> bool:
    import mlflow

    mlflow.set_experiment(experiment)
    if mlflow.search_runs(filter_string=f"tags.mlflow.runName = '{name}'", output_format="list"):
        return False
    with mlflow.start_run(run_name=name):
        mlflow.log_params(run["params"])
        mlflow.log_metrics(run["metrics"])
        mlflow.set_tags(run["tags"])
        for step, row in enumerate(run["curves"], start=1):
            mlflow.log_metrics({f"courbe/{k}": v for k, v in row.items()}, step=step)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kit", type=Path, required=True)
    parser.add_argument("--store", type=Path, default=Path("runs/mlflow.db"))
    parser.add_argument("--cache", type=Path, default=Path("runs/lot21"))
    args = parser.parse_args()
    import mlflow

    args.store.parent.mkdir(exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{args.store}")
    kit = args.kit.expanduser()
    jobs = [("fine-tuning-5-classes", n, training_run(kit, n)) for n in TRAININGS]
    jobs += [("comptage-maroc_02-officiel", n, count_run(kit, n)) for n in COUNTS]
    jobs += [("suivi-stride-frame-rate", n, r) for n, r in replay_runs(args.cache)]
    speed = kit / "lot21/logs/latence.log"
    if speed.exists():
        jobs += [("latence", n, r) for n, r in parse_latency(speed.read_text(encoding="utf-8"))]
    for experiment, name, run in jobs:
        state = "ajouté" if record(experiment, name, run) else "déjà là"
        print(f"{experiment} / {name} : {len(run['metrics'])} mesures, {state}")


if __name__ == "__main__":
    main()
