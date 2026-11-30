# ADR 0001 : YOLO26 plutôt que RF-DETR

- **Statut :** accepté
- **Date de rédaction :** 30/11/2026 (décision antérieure)

## Contexte

Le comptage a besoin d'un détecteur pré-entraîné. Le développement se fait sur un MacBook Air M4
sans ventilateur (MPS), et le déploiement prévu est une VM sans GPU : l'inférence sur CPU et la
taille du modèle comptent. Le dépôt est un projet académique public.

## Décision

Utiliser YOLO26 (variante nano, `yolo26n.pt`, poids COCO) via Ultralytics.

Critères : adéquation à une inférence sur CPU, petite taille du modèle, licence acceptable pour
un dépôt public académique.

**Aucune mesure comparative entre YOLO26 et RF-DETR n'a été faite dans ce projet.** Les critères
de performance sont une attente de conception, pas un résultat.

## Alternative

**RF-DETR.** Son atout principal ici est la licence Apache 2.0, plus permissive (à vérifier pour
la variante et la version qui seraient retenues).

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
- **À faire (étape G) :** mesurer vitesse et erreur de comptage sur CPU et MPS. Une comparaison
  avec RF-DETR serait nécessaire pour étayer ce choix par des chiffres.
