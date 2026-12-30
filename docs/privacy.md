# Conformité vie privée & protection des données (Loi n° 09-08 / CNDP)

Ce document recense les données traitées par **Traffic Agent**, les risques au regard de la
**loi marocaine n° 09-08** relative à la protection des personnes physiques à l'égard du traitement
des données à caractère personnel (contrôlée par la **CNDP**), les mesures techniques déjà en
place dans le code et les points à couvrir avant toute mise en production réelle.

---

## 1. Principes directeurs

1. **Finalité limitée et légitime :** analyse statistique du trafic routier (comptage par classe,
   sens et ligne) et aide à la détection d'anomalies (congestion, contre-sens, pic poids lourds).
   La plateforme **ne réalise aucune identification individuelle** (ni reconnaissance faciale, ni
   lecture automatique de plaques LAPI/ANPR, ni verbalisation).
2. **Minimisation dès la conception (*privacy by design*) :** aucune vidéo brute n'est conservée
   après comptage ; aucune image destinée à l'annotation n'est écrite sur disque sans floutage
   irréversible préalable.
3. **Sécurité et traçabilité :** accès API authentifié par JWT, secrets isolés (`SecretStr`),
   exécution dans des conteneurs sans privilèges (`uid 10001`) et bases non exposées hors réseau
   interne Docker.

---

## 2. Inventaire des données et cycle de vie

| Donnée | Caractère personnel ? | Traitement dans Traffic Agent | Rétention |
| --- | --- | --- | --- |
| **Vidéo envoyée à `POST /api/v1/videos`** | **Oui** (peut contenir visages et plaques) | Stockée temporairement dans `TA_UPLOAD_DIR` sous le nom `<job_id>.<ext>` le temps du traitement par le worker `arq`, puis **supprimée dans `finally:`** (`services/jobs.py`), en cas de succès, d'échec ou de refus (`413`, `415`, `422`, `503`). En cas d'arrêt brutal du worker, `fail_interrupted_jobs()` la supprime dès le redémarrage. | Quelques secondes à quelques minutes (jamais persistée) |
| **Image envoyée à `POST /api/v1/count/image`** | **Oui** (potentiellement) | Décodée et analysée uniquement en mémoire RAM (`cv2.imdecode`), jamais écrite sur disque. | Durée de la requête HTTP (~50–200 ms) |
| **Images extraites pour l'annotation (`traffic-agent extract`)** | **Anonymisées** | Floutage irréversible (pixellisation + flou gaussien) des visages (YOLO11n), plaques (YOLO11n) et bas-centre des véhicules ≥ 80 px (filet de sécurité, [ADR 0003](adr/0003-floutage-yolo-et-filet-de-securite.md)) **avant toute écriture disque**. Contrôle visuel via `apercu.jpg` et `manifest.csv`. | Durée du projet / jeu d'entraînement, hors Git |
| **Tables `jobs`, `crossing_events`, `incidents`** | **Non** (métadonnées anonymes) | Contiennent uniquement : identifiant de caméra, empreinte SHA-256 de la vidéo, horodatages UTC, classe de véhicule (`car`, `truck`, ...), ligne, sens, identifiant de suivi éphémère (`tracker_id` local à une vidéo) et résumé de règle. Aucune image, plaque ou visage. | Recommandé : 12 à 24 mois selon le besoin statistique |
| **Table `law_chunks` (RAG `pgvector`)** | **Non** | Textes réglementaires publics (Loi 52-05, Loi 09-08) et vecteurs d'embeddings. | Permanente |
| **Journaux HTTP (`structlog`) et limite de débit (`slowapi`)** | **Indirect** (adresse IP en cas de `429`) | Voir section 3 ci-dessous. | Recommandé : rotation ≤ 30 jours |

---

## 3. Point spécifique : adresses IP dans `slowapi` (décision du 30/11/2026)

Lorsqu'un client dépasse la limite de tentatives sur `POST /api/v1/auth/token` (`TA_LOGIN_RATE_LIMIT`,
par défaut `5/minute`), la bibliothèque `slowapi` émet un avertissement contenant l'adresse IP
source (donnée à caractère personnel indirect au sens de la loi 09-08).

**Mesures retenues :**
- **Journalisation minimale :** les requêtes normales journalisées par `RequestContextMiddleware`
  (`src/traffic_agent/api/middleware.py`) n'enregistrent que `method`, `path`, `status`,
  `duration_ms` et `request_id` — ni corps de requête, ni mot de passe, ni jeton JWT, ni adresse IP.
- **Rotation et accès restreint :** en déploiement (étape J), les journaux des conteneurs doivent
  être soumis à une rotation automatique (≤ 30 jours) et accessibles uniquement aux administrateurs.
- **Reverse proxy Caddy (étape J) :** `uvicorn` sera démarré avec `--proxy-headers` et
  `--forwarded-allow-ips=<ip_caddy>` pour éviter qu'une même IP proxy ne bloque tous les clients,
  tout en empêchant l'usurpation de l'en-tête `X-Forwarded-For`.

---

## 4. Règles impératives pour l'Agent IA (étape H) et le VLM (étape I-2)

- **Agent IA (`src/traffic_agent/agent/`) :**
  - Les requêtes SQL sont doublement verrouillées : liste blanche de tables (`jobs`,
    `crossing_events`, `incidents`, `law_chunks`), blocage syntaxique des écritures et transaction
    PostgreSQL forcée en `SET LOCAL TRANSACTION READ ONLY` avec `statement_timeout`.
  - Si un fournisseur LLM externe (`TA_AGENT_LLM_BASE_URL`) est activé, **seuls des agrégats
    statistiques anonymes, résumés d'incidents sans image et extraits publics de lois** lui sont
    transmis. En mode par défaut (`provider="local"`), **aucune donnée ne quitte le serveur**.
- **Pipeline VLM asynchrone (étape I-2, à venir) :**
  - **Exigence bloquante :** toute frame extraite d'une vidéo pour documenter un incident
    (`incidents.frame_path`) **doit impérativement passer par `Anonymizer.anonymize()`** (visages,
    plaques et filet de sécurité) avant d'être écrite sur disque ou transmise à un VLM, même local.
  - Les frames d'incidents floutées doivent avoir une politique de purge automatique (ex. 30 jours)
    après validation ou archivage.

---

## 5. Limites connues et formalités CNDP en production

- **Limites techniques du floutage (consignées dans l'[ADR 0003](adr/0003-floutage-yolo-et-filet-de-securite.md)) :**
  des visages très lointains (quelques pixels, non identifiables) ou des véhicules non détectés par
  YOLO26 peuvent échapper au floutage automatique. Pour le jeu d'annotation, la planche `apercu.jpg`
  permet un contrôle visuel systématique avant utilisation.
- **Cadre académique vs exploitation réelle :**
  dans le cadre du projet EMSI, les vidéos de test proviennent de sources publiques ou de prises de
  vue de l'équipe traitées hors-ligne et anonymisées avant annotation. Avant tout déploiement réel
  sur la voie publique marocaine, l'exploitant (collectivité ou gestionnaire d'infrastructure) doit :
  1. déposer la déclaration / demande d'autorisation appropriée auprès de la **CNDP** ;
  2. mettre en place la signalétique d'information du public sur les zones filmées ;
  3. activer HTTPS (Caddy, étape J), un compte PostgreSQL lecture seule dédié pour l'agent
     (`TA_AGENT_DATABASE_URL`) et la purge planifiée des journaux et frames d'incidents.
