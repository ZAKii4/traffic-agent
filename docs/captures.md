# Captures pour le rapport

## Étape A : hygiène
- [ ] Liste des exécutions CI : échec sur `main` du 18/11, puis succès du 30/11
- [ ] PR #6 avec le check `quality` vert
- [ ] Règle de protection de `main` (Settings → Branches)
- [ ] Sortie de `make lint && make test` (28 tests, couverture)
- [ ] Sortie du comptage de référence (10 franchissements)

## API existante
- [ ] Swagger (`/docs`)

## Étape B : API et persistance
- [ ] Réponse d'erreur RFC 9457 avec `X-Request-ID`
- [ ] Réponse 429 avec `Retry-After` après 5 connexions ratées
- [ ] Journaux JSON du serveur
- [ ] Swagger : erreurs documentées de la route de connexion
