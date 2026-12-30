# ADR 0007 — Moteur de règles déterministe et contrat de table `incidents` pour le VLM

- **Statut :** accepté
- **Date :** 27/12/2026
- **Étape :** I-1 (Règles métier et préparation VLM)

## Contexte

La feuille de route prévoit la détection d'incidents routiers puis leur enrichissement visuel par
un modèle Vision-Langage (VLM) dans une file asynchrone ([ADR 0004](0004-file-redis-et-worker-arq.md)).
Appeler un VLM sur chaque image d'une vidéo serait prohibitif en latence et en coût ; il faut
d'abord un filtre déterministe, rapide et explicable qui repère les anomalies à partir des passages
déjà comptés.

## Décision

- **Moteur de règles pur (`src/traffic_agent/rules/engine.py`) :** aucune dépendance à PostgreSQL,
  OpenCV ou au détecteur. Prend les `CrossingEvent` d'une vidéo, la configuration de caméra
  (`CameraConfig`) et la durée vidéo, et renvoie une liste triée de `DetectedIncident` :
  1. `wrong_way` (`high`) : franchissement en sens inverse de `expected_direction` sur une ligne ;
  2. `congestion` (`medium` / `high` à ≥ 1,5× seuil) : pic de débit sur fenêtre glissante avec
     *cooldown* d'une fenêtre pour éviter les alertes répétitives ;
  3. `heavy_vehicle_surge` (`medium`) : pic de poids lourds (`truck`, `bus`) sur fenêtre glissante ;
  4. `camera_silence` (`low` / `medium`) : 0 passage sur une vidéo atteignant `silence_min_duration_s`.
- **Configuration rétro-compatible :** `expected_direction` (facultatif sur chaque ligne) et bloc
  `rules` (facultatif sur chaque caméra) dans `configs/cameras.yaml`. Les caméras de test gelées
  (comme `lissasfa-passerelle`) ne sont pas modifiées.
- **Persistance atomique et contrat VLM (`incidents`, migration `0002`) :**
  - Les incidents sont enregistrés dans la même transaction que les `crossing_events` en fin de
    job (`services/jobs.py`), liés à `jobs.id` en `ON DELETE CASCADE`.
  - La table embarque dès l'étape I-1 les trois colonnes réservées au worker VLM de l'étape I-2 :
    `frame_path` (chemin de la frame **obligatoirement floutée** par `Anonymizer`),
    `vlm_status` (`not_requested`, `pending`, `done`, `failed`, défaut `not_requested`) et
    `vlm_summary`.
- **Exposition :** routes `GET /api/v1/incidents` (dédupliquées par défaut via `latest_done_jobs()`)
  et `GET /api/v1/incidents/{id}`, ainsi que l'onglet « Alertes & Incidents » dans Streamlit.

## Alternatives écartées

- **Détection d'incidents directement dans la boucle `count_frames` :** couplerait la logique métier
  au suivi vidéo et compliquerait le calcul de fenêtres glissantes et de silence caméra.
- **Table VLM séparée :** ajouterait une jointure supplémentaire alors que chaque incident possède
  au plus un diagnostic VLM.

## Conséquences

- **Testabilité à 100 % :** `rules/engine.py` est couvert à 100 % par des tests unitaires rapides
  sans base ni modèle.
- **Découplage entre coéquipiers :** le worker VLM (étape I-2) pourra consommer directement les
  lignes `incidents` créées par l'étape I-1 sans modifier le schéma de base ni casser l'API ou
  l'interface Streamlit.
- **Conformité loi 09-08 :** le remplissage futur de `frame_path` devra impérativement passer par
  `Anonymizer` avant écriture sur disque ou appel VLM (voir [privacy.md](../privacy.md)).
