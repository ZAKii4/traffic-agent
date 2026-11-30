# Journal du projet

Le plus récent en haut.

| Date | Étape | Travail réalisé | Problème rencontré | Solution ou décision | PR |
| --- | --- | --- | --- | --- | --- |
| 30/11/2026 | Hygiène | Plage de `uv_build` élargie à `>=0.10.7,<0.14` ; suppression automatique des branches après fusion | La CI avertissait que son uv (0.13.10) sortait de la plage `<0.11.0` ; `--delete-branch --auto` n'avait pas supprimé la branche de la #8 | La plage de la documentation (`>=0.13.10,<0.14`) faisait échouer `uv build` avec uv 0.10.7 en local. Plage élargie, vérifiée avec uv 0.10.7 et 0.13.10 ; réglage `delete_branch_on_merge` | #10 |
| 30/11/2026 | B. Décision | Limite de taille des envois | La limite vérifiée dans la route n'intervient qu'après réception de tout le formulaire | La limite en amont sera appliquée par Caddy à l'étape J (non en place d'ici là) | #10 |
| 30/11/2026 | B1. Détecteur | `build_detector()` utilisé par la CLI et l'API, paramètres `DetectorSettings`, référence des 10 événements versionnée ; sortie de la CLI identique à celle d'avant la modification | Le détecteur était construit à deux endroits ; `Settings` exige les secrets de l'API, inutiles à la CLI | `DetectorSettings` sans secret, dont hérite `Settings`. `--weights` prime sur `TA_MODEL_WEIGHTS` | #9 |
| 30/11/2026 | CI | `actions/checkout` v4 → v7, `setup-uv` v5 → v10.4.0 ; fusion automatique activée sur le dépôt | Actions visant Node 20, déprécié | `setup-uv` épinglé à une version complète : plus de tag majeur depuis la v8 | #8 |
| 30/11/2026 | A. Hygiène | Journal, registre des expériences, liste des captures, ADR 0001 | `docs/` ne contenait aucun fichier versionné | Documentation tenue dans le dépôt | #7 |
| 30/11/2026 | A. Hygiène | Protection de `main` : check `quality` obligatoire, branche à jour exigée, règle appliquée aux administrateurs | Aucune protection ni ruleset sur `main` | `enforce_admins: true`, pour que les administrateurs ne puissent pas contourner la CI | réglage GitHub |
| 30/11/2026 | A. Hygiène | Formatage de `api/deps.py` et `api/routers/auth.py`, CI de nouveau verte sur `main` | CI de `main` en échec depuis le 18/11 sur `ruff format --check` (tests non exécutés) | `ruff format`, sans changement de comportement | #6 |
| 18/11/2026 | API | API FastAPI, authentification JWT, comptage sur image, 9 tests | PR fusionnée alors que la CI échouait | Corrigé le 30/11 (#6, puis protection de `main`) | #5 |
| 18/11/2026 | CI | Workflow GitHub Actions (lint et tests), torch CPU sur Linux, README | Non consigné | Index `pytorch-cpu` limité à Linux | #4 |
| 18/11/2026 | Vision | Détecteur, pipeline et commande `traffic-agent count` (10/10 sur la démo), suppression des prototypes | `sv.ByteTrack` absent de supervision ≥ 0.31 | `ByteTrackTracker` du paquet `trackers`, méthode `update()` | #3 |
| 18/11/2026 | Configuration | Caméras et lignes en YAML, validées par Pydantic | Comptages incohérents quand les lignes étaient dupliquées entre scripts | Source unique : `configs/cameras.yaml` | #2 |
| 18/11/2026 | Vision | Compteur de franchissement de ligne, testé | Véhicule large non compté quand les 4 coins de la boîte devaient être dans le segment | Point bas-centre de la boîte | #1 |
