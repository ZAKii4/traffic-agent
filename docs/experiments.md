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

## Comptages sur la passerelle de Lissasfa (30/12/2026)

Protocole : `docs/protocole-precision.md`. Vidéos de l'équipe, de nuit, téléphone tenu à la main,
576×1024, 30 images/s : `maroc_01` (189,7 s) et `maroc_02` (206,1 s). Lignes fixées le 23/12/2026
avant tout comptage (commit `949e41c`, caméra `lissasfa-passerelle`).

- **Vérité terrain :** comptée à la main par une seule personne. L'incertitude de ce comptage
  n'est donc pas mesurée. `maroc_01` : 117 véhicules et 1 triporteur ; `maroc_02` : 124 passages.
- Des images de `maroc_01` ont servi à affiner les modèles à 5 classes : leurs comptages sur cette
  vidéo ne mesurent pas leur précision. YOLO26n et RF-DETR d'origine ne sont pas concernés.
- **`maroc_02` est réservée au test officiel** : aucun réglage n'est choisi dessus. Les outils
  d'expérience la refusent.
- Un passage est « trouvé » s'il existe sur la même ligne à 1,2 s au plus du comptage humain,
  décalage de frappe compris.

## Suivi, taille d'image et RF-DETR (30/12/2026)

- **Objectif :** répondre à trois questions prévues à l'étape G : fréquence d'images de ByteTrack,
  640 ou 1280 px avec `stride` 1 ou 2, YOLO26n ou RF-DETR Nano.
- **Protocole :** les détections de chaque modèle sont enregistrées une fois, puis rejouées dans
  le vrai pipeline. Une seule chose change donc à la fois. Confiance 0,25, mêmes lignes, poids COCO
  d'origine. Ni YOLO26n ni RF-DETR n'ont été entraînés sur ces vidéos.
- **Commandes :** `training/suivi_experiences.py`, `training/rfdetr_detections.py`,
  `training/evaluer_rejeu.py`. Mesures dans MLflow (`suivi-stride-frame-rate`, `latence`).

### Comptage sur `maroc_01` (117 véhicules)

| Modèle | stride | frame_rate | comptés | trouvés | bonne classe | en trop |
| --- | --- | --- | --- | --- | --- | --- |
| RF-DETR Nano | 1 | 30 | 111 | 106 | 99 | 5 |
| RF-DETR Nano | 2 | 30 | 111 | 106 | 100 | 5 |
| RF-DETR Nano | 2 | 15 | 111 | 106 | 100 | 5 |
| YOLO26n 1280 px | 1 | 30 | 99 | 94 | 85 | 5 |
| YOLO26n 1280 px | 2 | 30 | 99 | 94 | 86 | 5 |
| YOLO26n 1280 px | 2 | 15 | 98 | 93 | 85 | 5 |
| YOLO26n 640 px | 1 | 30 | 95 | 90 | 84 | 5 |
| YOLO26n 640 px | 2 | 30 | 95 | 90 | 83 | 5 |
| YOLO26n 640 px | 2 | 15 | 95 | 90 | 83 | 5 |

Sur `vehicles.mp4`, toutes les combinaisons comptent 10 passages. Avec les réglages du projet
(1280 px, `stride` 1), les événements sont **identiques à la référence**, à 30 comme à 25 images/s.
Les autres réglages décalent certains passages d'environ 0,1 s.

### Temps par image (médiane de 40 images, ms)

| Modèle | vidéo 4K, MPS | vidéo 4K, CPU | `maroc_01`, MPS | `maroc_01`, CPU |
| --- | --- | --- | --- | --- |
| YOLO26n 640 px | 14,5 | 22,8 | 9,8 | 20,8 |
| YOLO26n 1280 px | 21,5 | 77,3 | 17,5 | 68,8 |
| RF-DETR Nano | 57,1 | 73,4 | 29,6 | 53,9 |

MacBook Air M4 sur batterie, une mesure à la fois ; détection seule, sans lecture vidéo ni suivi.
Le CPU d'un Mac ne prédit pas la vitesse d'une VM.

### Lecture

- **`frame_rate` : aucun effet utile mesuré.** Le régler sur la fréquence réelle ne change rien à
  `stride` 1, et au plus un véhicule à `stride` 2. Le pipeline n'est pas modifié.
- **`stride` 2 : même comptage, à un véhicule près**, pour deux fois moins d'inférences.
- **1280 px contre 640 px :** 4 véhicules trouvés de plus, pour environ trois fois plus de temps
  sur CPU.
- **RF-DETR Nano trouve plus de véhicules que YOLO26n à 1280 px :** 13 véhicules trouvés par lui
  seul contre 1 par YOLO26n seul (McNemar exact, p = 0,002). L'écart vient surtout des motos :
  11 trouvées sur 15 contre 2. Voitures : 82 contre 80 sur 85 ; poids lourds : 13 contre 12 sur 17.
- **Limites :** une seule vidéo, une seule passerelle, de nuit, un seul compteur, 15 motos. Une
  confiance de 0,25 n'a pas forcément le même sens pour les deux modèles, et ce seuil n'a pas été
  étudié. Ce résultat ne se généralise pas sans d'autres vidéos.

## Coût des faux négatifs et des faux positifs (01/01/2027)

- **Objectif :** savoir ce que coûte chaque erreur et quel seuil la réduit (ADR 0009).
- **Configuration :** YOLO26n, 1280 px, `stride` 1, vidéo de développement `maroc_01` (117 véhicules).
- **Commande :** `uv run python training/cout_erreurs.py --detections … --video … --camera
  lissasfa-passerelle --fiche …`, détections enregistrées une fois à partir de 0,05.

| Seuil du suivi | FN | FP | rappel | précision |
| --- | --- | --- | --- | --- |
| 0,6 | 17 | 6 | 0,855 | 0,943 |
| 0,7 (actuel) | 23 | 5 | 0,803 | 0,949 |
| 0,8 | 31 | 4 | 0,735 | 0,956 |

| Classe (réglages actuels) | VP | FN | FP | rappel | précision |
| --- | --- | --- | --- | --- | --- |
| voiture | 79 | 6 | 9 | 0,929 | 0,898 |
| poids lourd | 6 | 11 | 5 | 0,353 | 0,545 |
| moto | 0 | 15 | 0 | 0 | non mesuré |

- **Lecture :** le modèle de départ convient aux voitures, pas aux motos ni aux poids lourds de nuit.
  La moyenne cache ce défaut : il faut toujours donner les scores par classe.
- **Limite :** une vidéo, une seule personne a compté.

## Limites

- Les lignes ont été ajustées sur la vidéo qui sert à mesurer l'erreur. Le 10 / 10 est une
  référence de non-régression, **pas une estimation de la précision** sur une autre vidéo.
- La référence vient d'une seule vidéo courte, 10 franchissements : ni nuit, ni pluie, ni trafic
  marocain.
- La référence n'est pas encore automatisée (test `slow` à écrire).
