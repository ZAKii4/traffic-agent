# ADR 0003 — Floutage : YOLO visages et plaques, plus un filet de sécurité

- **Statut :** accepté (22/12/2026)
- **Étape :** G (préparation des données)

## Contexte

La loi 09-08 impose de traiter la vidéo comme une donnée personnelle. Pour le jeu d'images
marocain à annoter, aucune image non floutée ne doit être écrite sur le disque : visages et
plaques doivent être floutés dès l'extraction. L'équipe a demandé d'utiliser des modèles YOLO.

Un essai sur 6 images (rues marocaines de jour, conduite, passerelle de nuit à Lissasfa) a
montré que :

- le modèle de visages trouve tous les visages visibles, en environ 40 ms par image sur CPU ;
- le modèle de plaques est irrégulier sur les plaques marocaines : de 0 à 2 plaques par image
  selon le modèle (n ou s) et la résolution (640 ou 1280), et une plaque bien lisible n'a été
  floutée dans aucun réglage. Il a surtout appris sur des plaques étrangères.

## Décision

Trois sources de zones à flouter, appliquées avant toute écriture :

1. **Visages :** YOLO11n visages (AdamCodd/YOLOv11n-face-detection, ONNX, Apache-2.0).
2. **Plaques :** YOLO11n plaques (morsetechlab/yolov11-license-plate-detection v1n, ONNX,
   AGPL-3.0, la même licence que YOLO26).
3. **Filet de sécurité :** pour chaque voiture, moto, bus ou camion détecté par YOLO26 et large
   d'au moins 80 px (`TA_PLATE_FALLBACK_MIN_PX`), la bande où se trouve la plaque (15 à 85 % de
   la largeur, 65 à 100 % de la hauteur de la boîte) est floutée aussi.

Floutage irréversible : pixellisation puis flou gaussien, boîtes agrandies de 15 %.
Poids en ONNX : un `.pt` est un fichier pickle qui peut exécuter du code à l'ouverture.
Ils sont hors Git, téléchargés par `make models` et vérifiés par leur empreinte SHA-256.

## Alternatives écartées

- **Modèle de plaques seul, avec une revue manuelle d'un échantillon :** des plaques lisibles
  resteraient dans le jeu de données.
- **Entraîner un détecteur de plaques marocaines :** le plus précis, mais il faut d'abord
  annoter des centaines de plaques. Reporté à plus tard dans l'étape G.
- **Détecteur de visages OpenCV (Haar) :** plus léger, mais beaucoup moins fiable sur les
  visages de profil ou petits.

## Conséquences

- Plus aucune plaque lisible sur les véhicules proches, mais un morceau de pare-chocs est flouté.
  L'effet sur l'entraînement devrait être faible, et c'est cohérent avec la production, où les
  vidéos seront aussi floutées dès l'ingestion.
- Un véhicule que YOLO26 ne détecte pas et dont la plaque échappe au modèle de plaques reste
  non flouté : la planche d'aperçu par vidéo sert à le repérer.
- Le floutage dépend de YOLO26 : changer de détecteur impose de revérifier les classes porteuses
  de plaque (`TA_PLATE_VEHICLE_CLASSES`).
- Le modèle de plaques est sous AGPL-3.0 : même contrainte que YOLO26 pour un usage commercial.
