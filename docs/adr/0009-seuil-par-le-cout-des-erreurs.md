# 0009. Choisir le seuil par le coût des erreurs

- Statut : proposé (le réglage en service ne change pas encore)
- Date : 2027-01-01

## Contexte

Le comptage fait deux erreurs : un véhicule manqué (faux négatif, FN) et un véhicule compté en trop
(faux positif, FP). Baisser un seuil réduit en général les FN et augmente les FP. Le bon seuil
dépend donc du prix de chaque erreur, qui dépend de l'usage.

| Usage | Faux négatif | Faux positif | Erreur la plus chère |
| --- | --- | --- | --- |
| Statistiques de trafic | trafic sous-estimé | trafic surestimé | la même : 1 pour 1 |
| Dimensionner une voie ou un feu | aménagement trop petit, durable | étude un peu large | FN |
| Suspicion d'incident | incident jamais vu | quelques minutes de relecture humaine | FN |
| Sanction automatique | conducteur non sanctionné | innocent sanctionné | FP : usage exclu du projet |

Aucun prix réel n'est connu. Les rapports FN/FP ci-dessous sont des **hypothèses** ; aucun montant en
dirhams n'est avancé.

## Mesure

Coût = FN x coût d'un FN + FP x coût d'un FP (cours, chapitre 13). YOLO26n 1280 px sur `maroc_01`
(117 véhicules comptés à la main par une personne), vidéo de développement.
Commande : `training/cout_erreurs.py`.

Le seuil du **détecteur** n'a presque aucun effet : de 0,05 à 0,35, FN reste entre 21 et 23 et FP à 5.
Le suivi ByteTrack n'ouvre une piste qu'à partir d'une confiance de 0,7 et masque ce réglage.
C'est donc le seuil du **suivi** qui compte :

| Seuil du suivi | FN | FP | coût si FN = FP | coût si FN = 3 FP | coût si FN = 7 FP |
| --- | --- | --- | --- | --- | --- |
| 0,6 | 17 | 6 | 23 | 57 | 125 |
| 0,7 (actuel) | 23 | 5 | 28 | 74 | 166 |
| 0,8 | 31 | 4 | 35 | 97 | 221 |

Sous 0,6, rien ne change : ByteTrack a un second seuil interne à 0,6.

Le seuil théorique du cours, FP / (FP + FN), vaut 0,50 pour 1 pour 1 et 0,25 pour 3 pour 1. Il ne
s'applique pas ici : il suppose des confiances calibrées et une décision par image, alors qu'un
véhicule est décidé sur toute une piste.

## Décision

1. Le seuil se choisit par le coût, sur une vidéo de développement, jamais sur `maroc_02`.
2. **0,6 est proposé** : moins cher pour tous les rapports testés (de 0,5 à 20), et la référence des
   10 passages reste identique.
3. Il n'est **pas encore activé** : 6 véhicules de plus sur une seule vidéo ne suffisent pas. Il faut
   le même résultat sur une deuxième vidéo de développement.

## Conséquences

- Le seuil ne répare pas le modèle : à 0,7, 15 motos sur 15 et 11 poids lourds sur 17 sont manqués ou
  mal classés. C'est l'objet de l'entraînement, pas d'un seuil.
- Une classe fausse coûte deux fois : un FN pour la vraie classe, un FP pour l'autre.
- Si le modèle change, la mesure est à refaire.
