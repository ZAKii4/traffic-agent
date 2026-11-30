"""La référence versionnée reste cohérente avec la vérité terrain (sans modèle ni vidéo)."""

import json
from collections import Counter
from pathlib import Path

REFERENCE = Path(__file__).parents[1] / "reference" / "demo-autoroute.jsonl"


def test_la_reference_respecte_la_verite_terrain() -> None:
    events = [json.loads(line) for line in REFERENCE.read_text(encoding="utf-8").splitlines()]
    totals = Counter((e["line_id"], e["direction"], e["class_name"]) for e in events)
    assert totals == {
        ("vers_camera", "in", "car"): 5,
        ("vers_camera", "in", "truck"): 2,
        ("s_eloigne", "out", "car"): 3,
    }
