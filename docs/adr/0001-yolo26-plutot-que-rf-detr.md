# ADR 0001 : YOLO26 plutôt que RF-DETR

- **Statut :** accepté, **à réexaminer** (mesures du 30/12/2026 ci-dessous)
- **Date de rédaction :** 30/11/2026 (décision antérieure)

## Contexte

Le comptage a besoin d'un détecteur pré-entraîné. Le développement se fait sur un MacBook Air M4
sans ventilateur (MPS), et le déploiement prévu est une VM sans GPU : l'inférence sur CPU et la
taille du modèle comptent. Le dépôt est un projet académique public.

## Décision

Utiliser YOLO26 (variante nano, `yolo26n.pt`, poids COCO) via Ultralytics.

Critères : adéquation à une inférence sur CPU, petite taille du modèle, licence acceptable pour
un dépôt public académique.

Au moment de la décision, aucune mesure comparative n'existait : les critères de performance
étaient une attente de conception. Les mesures ont été faites le 30/12/2026.

## Mesures du 30/12/2026

Détail et limites : `docs/experiments.md`, « Suivi, taille d'image et RF-DETR ».

| Critère | YOLO26n 640 px | YOLO26n 1280 px (réglage du projet) | RF-DETR Nano |
| --- | --- | --- | --- |
| Véhicules trouvés, `maroc_01` (117) | 90 | 94 | **106** |
| Bonne classe | 84 | 85 | **99** |
| Référence `vehicles.mp4` (10) | 10 | 10 | 10 |
| CPU, vidéo 4K / `maroc_01` (ms/image) | **22,8 / 20,8** | 77,3 / 68,8 | 73,4 / 53,9 |
| MPS, vidéo 4K / `maroc_01` (ms/image) | **14,5 / 9,8** | 21,5 / 17,5 | 57,1 / 29,6 |
| Taille des poids | 5,5 Mo | 5,5 Mo | 366 Mo (fichier publié) |
| Licence | AGPL-3.0 | AGPL-3.0 | **Apache 2.0** (paquet `rfdetr` 1.14.2) |

- **La vitesse sur CPU ne justifie plus YOLO26n à 1280 px :** RF-DETR Nano est aussi rapide ou
  plus rapide. YOLO26n reste nettement plus rapide à 640 px, et sur MPS.
- **La précision mesurée est en faveur de RF-DETR**, surtout pour les motos, mais sur une seule
  vidéo de nuit.
- **La décision n'est pas changée ici.** Il faut d'abord d'autres vidéos comptées à la main, une
  mesure sur une VM sans GPU, et comparer avec le modèle affiné sur nos 5 classes, qui reconnaît
  les taxis. RF-DETR d'origine ne les connaît pas.

## Alternative

**RF-DETR.** Son atout principal ici est la licence Apache 2.0, plus permissive (vérifiée pour
le paquet `rfdetr` 1.14.2 ; à revérifier pour toute autre variante).

## Conséquences

- **Licence :** YOLO26 est sous AGPL-3.0. Un usage commercial demanderait une licence
  Ultralytics ou un changement de détecteur.
- **Isolation :** le pipeline ne dépend que du contrat `DetectorLike` (`names` et `detect()`).
  La logique d'inférence est dans `vision/detector.py`, et `build_detector()` est l'unique point
  de construction du détecteur pour la CLI et l'API (étape B1).
- **Points à contrôler en cas de changement :** le nom des poids par défaut (`settings.py`,
  `TA_MODEL_WEIGHTS`) et les identifiants de classes, dans `configs/cameras.yaml` et
  `vehicle_classes` (`[1, 2, 3, 5, 7]`), qui dépendent de la table de classes du modèle. La
  référence 10 / 10 doit être rejouée.
- **À faire :** les trois vérifications citées plus haut avant de confirmer ou de changer ce choix.
