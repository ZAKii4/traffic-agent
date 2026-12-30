# Protocole de mesure de précision du comptage

Le 10/10 de la vidéo de démonstration est une **référence de non-régression**, pas une mesure de
précision : les lignes ont été réglées sur cette même vidéo. Pour mesurer la précision, on
compte sur des vidéos que le système n'a jamais vues, en suivant ces règles.

## Règles

1. **Vidéos de test séparées.** Elles ne servent jamais à l'entraînement ni au réglage
   (`data/test_maroc/`, images extraites à part dans `data/frames_test/`).
2. **Lignes fixées avant tout comptage**, d'après la règle de placement du projet, sans regarder
   de détection, et versionnées dans `configs/cameras.yaml` avant la vérité terrain. On ne les
   modifie plus après avoir vu les résultats ; un nouveau réglage demande d'autres vidéos.
3. **Vérité terrain humaine**, comptée sur la vidéo de relecture, qui montre les mêmes lignes et
   le temps, mais aucune détection (pour ne pas influencer la personne qui compte).
4. **Comptage automatique seulement après** l'enregistrement de la vérité terrain.
5. **Tous les résultats sont publiés**, bons ou mauvais, avec leurs limites.

## Étapes

```bash
# 1. Vidéo de relecture (lignes jaunes et temps tracés)
uv run traffic-agent review-video --video data/test_maroc/maroc_01.mp4 \
    --camera lissasfa-passerelle --output data/test_maroc/comptage/maroc_01_lignes.mp4

# 2. Compter à la main, au clavier, dans une page locale (une fiche par personne)
uv run traffic-agent manual-count --video data/test_maroc/comptage/maroc_01_lignes.mp4 \
    --camera lissasfa-passerelle --line vers_camera:in --line s_eloigne:out \
    --counted-by Prenom

# 3. Comptage automatique, puis comparaison
uv run traffic-agent count --video data/test_maroc/maroc_01.mp4 \
    --camera lissasfa-passerelle --out runs/maroc_01.jsonl
uv run traffic-agent evaluate --events runs/maroc_01.jsonl \
    --truth data/ground_truth/maroc_01_prenom.yaml --out runs/maroc_01_evaluation.json
```

La page n'affiche aucune détection : elle lit la vidéo de relecture et enregistre chaque frappe
avec son temps (`maroc_01_prenom.passages.json`). La fiche `maroc_01_prenom.yaml`, lue par
`evaluate`, n'est écrite que lorsque toutes les lignes sont déclarées terminées : un comptage
partiel ne peut pas passer pour une vérité terrain. Fermer la page ne perd rien, relancer la même
commande reprend le comptage. Touches : `v` voiture, `m` moto, `p` poids lourd, `b` vélo,
`t` triporteur ou autre, espace pour la pause, flèches pour avancer image par image, retour arrière
pour annuler, `d` pour signaler un doute, `z` pour zoomer.

## Marquer les taxis (après le comptage)

```bash
uv run traffic-agent mark-taxis --video data/test_maroc/comptage/maroc_02_lignes.mp4 \
    --counted-by Prenom
```

La page montre une par une les « voiture » de sa propre fiche, en boucle autour du passage :
`t` taxi, `v` voiture, `d` douteux, flèches pour revenir ou avancer, espace pour figer l'image.
Aucune prédiction n'est affichée. La commande refuse un comptage non terminé et ne lit que la
fiche de la personne indiquée : chacun marque les siens sans voir les réponses de l'autre.

La fiche de comptage n'est pas modifiée. Les réponses vont dans `maroc_02_prenom.taxis.json`, et
une copie de la fiche telle qu'elle était au premier lancement est gardée dans `origine/`.

## Comment compter

- Un véhicule compte **quand le bas de ses roues franchit la ligne jaune**, à l'intérieur du
  segment : c'est le point que le système utilise (bas-centre de la boîte).
- Chaque ligne ne concerne que sa chaussée : `vers_camera` (gauche, véhicules qui arrivent),
  `s_eloigne` (droite, véhicules qui s'éloignent).
- Un véhicule déjà sur la ligne à la première image, ou qui la touche sans la franchir, ne compte
  pas.
- Classes : **voiture** (y compris taxis, petites camionnettes, pick-up), **moto** (et scooters),
  **poids lourd** (camions, bus, autocars, minibus, grands fourgons), **vélo**.
- **Minibus et grands fourgons** (à toit haut, type Sprinter ou Master) : poids lourds. Règle
  précisée le 30/12/2026, après les comptages de `maroc_01` et `maroc_02`, qui la suivaient déjà
  dans les cas relus à l'image. Un modèle entraîné avec une autre règle fait donc ici des erreurs
  de classe : elles restent comptées comme telles.
- **Triporteurs et trottinettes :** aucune catégorie ne leur correspond et le modèle n'a pas de
  classe pour eux. Ils sont signalés dans les notes (`t`), hors des totaux.
- Une ligne à la fois, à 0,5× ; signaler les cas douteux (`d`), ils sont listés dans `notes`.
- Le comptage est fait par une personne. Un comptage produit par une autre IA n'est pas une vérité
  terrain : il mesurerait l'écart entre deux systèmes automatiques.
- Idéalement, deux personnes comptent séparément et comparent : l'écart entre elles donne
  l'incertitude de la vérité terrain elle-même.

## Indicateurs (`traffic-agent evaluate`)

| Indicateur | Définition |
| --- | --- |
| Écart net | compté − réel, toutes lignes confondues (des erreurs peuvent se compenser) |
| Erreur absolue | somme des \|compté − réel\| par ligne et par sens : un excès sur une ligne ne compense pas un manque sur l'autre |
| Erreur relative | erreur absolue / nombre réel de véhicules |
| MAE | erreur absolue moyenne par case (ligne, sens) |
| Erreurs de classe | somme des \|écarts\| par classe : une camionnette comptée « camion » est une erreur de classe, pas de comptage |

La correspondance entre classes détectées et classes humaines est dans `evaluation.py`
(`car` → voiture, `motorcycle` → moto, `bus` et `truck` → poids lourd, `bicycle` → vélo).
