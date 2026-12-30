"""Compare les comptages rejoués à une fiche humaine, passage par passage (aucun modèle lancé).

    uv run python training/evaluer_rejeu.py --rejeu runs/lot21/maroc_01_rejeu.json \
        --fiche data/ground_truth/maroc_01_zakaria.passages.json

Règles du test officiel : même ligne, 1,2 s au plus autour du décalage de frappe (0,1 s vers la
caméra, 0,7 s en s'éloignant), affectation optimale sans regarder la classe.
"""

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from traffic_agent.evaluation import CLASS_GROUPS

LAG = {"vers_camera": 0.1, "s_eloigne": 0.7}
EXPECTED = {"vers_camera": "in", "s_eloigne": "out"}
TOLERANCE_S = 1.2


def compare(events: list[dict[str, Any]], passages: list[dict[str, Any]]) -> dict[str, int]:
    """Nombres bruts : comptés, trouvés, bonne classe, manqués, en trop."""
    total = {"humain": 0, "compte": 0, "trouves": 0, "bonne_classe": 0}
    for line, lag in LAG.items():
        truth = [(p["time_s"], p["vehicle"]) for p in passages if p["line_id"] == line]
        found = [
            (float(e["video_time_s"]), CLASS_GROUPS[e["class_name"]])
            for e in events
            if e["line_id"] == line and e["direction"] == EXPECTED[line]
        ]
        gap = np.array([[abs(f[0] - t[0] - lag) for f in found] for t in truth])
        gap = gap.reshape(len(truth), len(found))
        rows, cols = linear_sum_assignment(np.where(gap <= TOLERANCE_S, gap, 1e3))
        pairs = [(i, j) for i, j in zip(rows, cols, strict=True) if gap[i, j] <= TOLERANCE_S]
        # Triporteur (« autre ») : ni juste ni faux, retiré des deux côtés.
        others = {i for i, t in enumerate(truth) if t[1] == "autre"}
        ignored = {j for i, j in pairs if i in others}
        kept = [(i, j) for i, j in pairs if i not in others]
        total["humain"] += len(truth) - len(others)
        total["compte"] += len(found) - len(ignored)
        total["trouves"] += len(kept)
        total["bonne_classe"] += sum(truth[i][1] == found[j][1] for i, j in kept)
    total["manques"] = total["humain"] - total["trouves"]
    total["en_trop"] = total["compte"] - total["trouves"]
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rejeu", type=Path, required=True)
    parser.add_argument("--fiche", type=Path, required=True)
    parser.add_argument("--sortie", type=Path, help="mesures en JSON, lues par mlflow_import.py")
    args = parser.parse_args()
    if "maroc_02" in args.fiche.name:
        raise SystemExit("maroc_02 est réservée au test officiel")
    passages = json.loads(args.fiche.read_text(encoding="utf-8"))["passages"]
    print("| Modèle | stride | frame_rate | comptés | trouvés | bonne classe | manqués | en trop |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    rows: dict[tuple[str, int, float], dict[str, Any]] = {}
    for run in json.loads(args.rejeu.read_text(encoding="utf-8")):
        key = (run["modele"], run["stride"], round(run["frame_rate"], 1))
        if key in rows:  # vidéo à 30 images/s : fréquence réelle et valeur par défaut identiques
            continue
        r = compare(run["events"], passages)
        rows[key] = {**dict(zip(("modele", "stride", "frame_rate"), key, strict=True)), **r}
        print(
            f"| {run['modele']} | {run['stride']} | {run['frame_rate']:.1f} | {r['compte']} | "
            f"{r['trouves']}/{r['humain']} | {r['bonne_classe']}/{r['humain']} | "
            f"{r['manques']} | {r['en_trop']} |"
        )
    if args.sortie:
        args.sortie.write_text(json.dumps(list(rows.values()), indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
