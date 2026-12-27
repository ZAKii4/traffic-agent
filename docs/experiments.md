# Registre des expériences

Vidéo : `vehicles.mp4` (supervision, autoroute à deux chaussées, 3840×2160, 25 fps, 21,5 s,
538 images). Non versionnée.

La vérité terrain dépend de la position des lignes : les effectifs de référence diffèrent donc
d'une expérience à l'autre. L'erreur porte sur le nombre de véhicules comptés. Aucune de ces
expériences n'a encore de suivi MLflow (prévu à l'étape G).

## Comptage

Objectif : trouver une configuration de lignes et un critère de franchissement fiables.
Les positions sont exprimées en pourcentage de la hauteur de l'image. Les paramètres qui ne
figurent pas dans le tableau n'ont pas été consignés pour les expériences 1 à 4.

| Exp. | Configuration | Compté / réel | Erreur | Interprétation |
| --- | --- | --- | --- | --- |
| 1 | Ligne unique à 60 %, déclenchement sur les 4 coins de la boîte | 7 / 10 | ~30 % | Configuration de départ |
| 2 | Deux lignes à 45 %, suivis `-1` filtrés, imgsz 1280 | 6 / 7 | ~14 % | Plusieurs paramètres décrits à la fois : effet de chacun non isolé |
| 3 | Gauche à 58 %, 4 coins | 7 / 8 | ~12 % | Camion large manqué : critère biaisé contre les véhicules larges |
| 4 | Gauche à 58 %, point bas-centre, configuration unique | 8 / 8 | 0 % | Le point bas-centre récupère le véhicule manqué |
| 5 | Gauche à 75 %, droite à 45 %, point bas-centre | 10 / 10 | 0 % | Configuration retenue |

## Référence de non-régression (expérience 5)

- Commande : `uv run traffic-agent count --video vehicles.mp4 --camera demo-autoroute`
- Configuration : `configs/cameras.yaml` (`stride` 1, classes `[1, 2, 3, 5, 7]`),
  `yolo26n.pt`, imgsz 1280, confiance 0,25, périphérique choisi par `best_device()`.
- Vérité terrain : 7 véhicules vers la caméra (dont 2 camions), 3 qui s'éloignent.

Rejouée le 30/11/2026 sur le MacBook Air M4 (commit `fb7e13d` ; ultralytics 8.4.215,
supervision 0.31.7, trackers 2.7.0, torch 2.15.0) : **10 / 10**.

| Ligne | Sens | Classe | Nombre |
| --- | --- | --- | --- |
| `vers_camera` | `in` | `car` | 5 |
| `vers_camera` | `in` | `truck` | 2 |
| `s_eloigne` | `out` | `car` | 3 |

Les 10 événements complets sont versionnés dans `tests/reference/demo-autoroute.jsonl`, avec les
empreintes de la vidéo et des poids dans `demo-autoroute.meta.json`.

### Rejouée dans Docker (23/12/2026)

Image `traffic-agent:local` (Linux arm64, Python 3.12, torch 2.15.0+cpu), processeur seul, sur le
MacBook Air M4 (Docker Desktop, 10 processeurs, 12 Go) ; mêmes poids (SHA-256 `9b09cc8b…`).

| Chemin | Résultat | Durée (538 images) |
| --- | --- | --- |
| CLI hors Docker, MPS (30/11, rappel) | 10 / 10 | ~13 s |
| CLI dans le conteneur | 10 / 10, événements identiques | 1 min 53 (chargement compris) |
| API → Redis → worker → PostgreSQL, conteneurs | 10 / 10, événements identiques | 129 s (≈ 4,2 images/s) |

Interprétation : le résultat ne dépend ni du périphérique ni de l'environnement ; le processeur
seul est environ 10 fois plus lent. Comparaison imgsz 640 / 1280 sur processeur à faire à l'étape G.

## Floutage : essai des détecteurs (22/12/2026)

- **Objectif :** choisir comment flouter visages et plaques avant d'extraire les images du jeu
  marocain (ADR 0003).
- **Données :** 6 images extraites de vidéos de l'étape G : 2 de rues de Marrakech filmées à la
  main, 1 de conduite à Casablanca, 1 autre vidéo de rue, 2 de la passerelle de Lissasfa de nuit.
- **Configuration :** modèles ONNX sur CPU (onnxruntime), seuil de confiance 0,25 pour les
  visages et 0,15 pour les plaques. Nombre de plaques par image, dans l'ordre des images
  (Jc3HxN, Kiw_jW, Q1i_aI, maroc_01, maroc_02, q4qpwp) :

| Modèle de plaques | imgsz | Plaques détectées | Temps par image |
| --- | --- | --- | --- |
| YOLO11n | 640 | 0, 2, 0, 0, 0, 1 | non significatif (1er passage, chargement compris) |
| YOLO11n | 1280 | 0, 1, 0, 0, 0, 2 | ~58 ms |
| YOLO11s | 640 | 0, 0, 0, 0, 1, 1 | ~37 ms |
| YOLO11s | 1280 | 0, 0, 1, 1, 2, 0 | ~105 ms |

- **Visages (YOLO11n, imgsz 640) :** 3, 0, 3, 0, 0, 0. Vérifié à l'œil : tous les visages visibles
  sont trouvés (aucun visage visible sur les images de conduite et de nuit).
- **Interprétation :** le modèle de plaques ne suffit pas sur les plaques marocaines ; aucun
  réglage ne floute la plaque bien lisible d'une camionnette. D'où le filet de sécurité sur le
  bas-centre des véhicules (ADR 0003).
- **Limites :** 6 images seulement, sans vérité terrain annotée : c'est un constat qualitatif,
  pas une mesure de rappel. Pas encore de suivi MLflow.

## Précision sur vidéos jamais vues : Lissasfa (en cours)

Protocole : `docs/protocole-precision.md`. Vidéos de l'équipe, passerelle de Lissasfa
(Casablanca), de nuit, téléphone tenu à la main, 576×1024, 30 images/s : `maroc_01` (189,7 s,
5 689 images) et `maroc_02` (206,1 s, 6 182 images). Jamais utilisées pour l'entraînement ni le
réglage.

- **Lignes fixées le 23/12/2026 avant tout comptage** (commit `949e41c`, caméra
  `lissasfa-passerelle`) : `vers_camera` à 75 % de la hauteur (chaussée de gauche, de 0 à 43 %
  de la largeur), `s_eloigne` à 64 % (chaussée de droite, de 53 à 84 %), horizon à 52 %.
  Placement vérifié sur 4 images, sans détection.
- Configuration du détecteur : celle de la référence (`yolo26n.pt`, imgsz 1280, confiance 0,25,
  `stride` 1, classes `[1, 2, 3, 5, 7]`).
- Vérité terrain : **à compter par l'équipe** (`data/ground_truth/maroc_0X.yaml`).
- Résultat : à venir, après la vérité terrain.

## À faire à l'étape G

### Fréquence d'images de ByteTrack (30 ou 25)

- **Constat :** le pipeline crée `ByteTrackTracker()` sans paramètre. Sa valeur par défaut est
  `frame_rate=30.0`, alors que la vidéo de démo est à 25 images/s.
- **Objectif :** mesurer l'effet de la fréquence réelle de la vidéo (divisée par `stride`) sur
  les identifiants de suivi et sur le comptage.
- **Protocole :** même vidéo, mêmes lignes, même modèle ; seul `frame_rate` change (30 puis 25).
  Comparer les événements à la référence, avec suivi dans MLflow.
- **Statut :** non mesuré. Aucun réglage du suivi n'est modifié à l'étape B.

## Limites

- Les lignes ont été ajustées sur la vidéo qui sert à mesurer l'erreur. Le 10 / 10 est une
  référence de non-régression, **pas une estimation de la précision** sur une autre vidéo.
- Une seule vidéo courte, 10 franchissements : ni nuit, ni pluie, ni trafic marocain.
- La référence est automatisée via `tests/db/test_videos_real.py` (`make test-slow`).

## Évaluation RAG juridique `pgvector` (27/12/2026, étape H)

- **Objectif :** mesurer le rappel de la recherche vectorielle `pgvector` sur le corpus marocain
  (`configs/moroccan_traffic_law.yaml`, 10 articles Loi 52-05 et Loi 09-08) en mode local
  (`HashEmbedder`, dimension 384, distance cosinus).
- **Banc automatisé (`tests/db/test_agent_eval.py`) :** 6 questions couvrant 6 catégories
  distinctes (`contre_sens`, `congestion`, `vitesse`, `poids_lourds`, `deux_roues`, `vie_privee`).
- **Résultat :** **6 / 6 (100 % Recall@3)** sur PostgreSQL 16 (`pgvector/pgvector:pg16`).
- **Limite :** petit corpus structuré (10 articles) et embeddings lexicaux/sous-lexicaux locaux ;
  un test avec des formulations plus éloignées et un modèle dense (Ollama / OpenAI) reste à mener
  si le corpus s'agrandit.
