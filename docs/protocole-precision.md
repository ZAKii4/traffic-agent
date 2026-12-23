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

# 2. Compter à la main et remplir data/ground_truth/maroc_01.yaml

# 3. Comptage automatique, puis comparaison
uv run traffic-agent count --video data/test_maroc/maroc_01.mp4 \
    --camera lissasfa-passerelle --out runs/maroc_01.jsonl
uv run traffic-agent evaluate --events runs/maroc_01.jsonl \
    --truth data/ground_truth/maroc_01.yaml --out runs/maroc_01_evaluation.json
```

## Comment compter

- Un véhicule compte **quand le bas de ses roues franchit la ligne jaune**, à l'intérieur du
  segment : c'est le point que le système utilise (bas-centre de la boîte).
- Chaque ligne ne concerne que sa chaussée : `vers_camera` (gauche, véhicules qui arrivent),
  `s_eloigne` (droite, véhicules qui s'éloignent).
- Un véhicule déjà sur la ligne à la première image, ou qui la touche sans la franchir, ne compte
  pas.
- Classes : **voiture** (y compris taxis, camionnettes, pick-up), **moto** (et scooters),
  **poids lourd** (camions, bus, autocars), **vélo**.
- Ralentir la lecture (QuickTime : Option + flèche droite par image, ou lecture à 0,5×) ;
  noter le temps affiché pour chaque cas douteux dans `notes`.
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
