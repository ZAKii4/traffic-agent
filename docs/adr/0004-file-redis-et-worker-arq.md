# ADR 0004 — File Redis et worker arq

- **Statut :** accepté (22/12/2026)
- **Étape :** C (worker et file)

## Contexte

À l'étape B, l'API traitait les vidéos dans son propre processus (`BackgroundTasks`), un seul
traitement à la fois grâce à un verrou. Conséquences : l'API devait charger le modèle, un
redémarrage de l'API perdait les traitements en cours, et l'API et le calcul ne pouvaient pas
être déployés ni dimensionnés séparément.

## Décision

- **File Redis 7 + arq.** L'API enregistre la vidéo, crée le job (`pending`) et met en file un
  message `(job_id, chemin de la vidéo, caméra)`. Un **worker séparé** (même code, même image
  Docker à l'étape D) charge le modèle une seule fois et traite les jobs.
- **Un traitement à la fois** (`max_jobs=1`) : le détecteur n'est pas partagé entre plusieurs
  traitements simultanés. Pour aller plus vite, on lance plusieurs workers.
- **Pas de relance automatique** (`max_tries=1`) : un traitement qui échoue passe à `failed` avec
  un message ; l'utilisateur renvoie la vidéo s'il le souhaite.
- **Messages en JSON**, pas en pickle (le choix par défaut d'arq) : lire un pickle venu de Redis
  peut exécuter du code si quelqu'un écrit dans Redis.
- **Reprise après arrêt brutal :** au démarrage, le worker passe à `failed` les jobs restés
  `running` et supprime leur vidéo, nommée d'après le job.
- **L'API reste disponible sans Redis :** connexion au premier envoi ; si Redis est injoignable,
  l'envoi répond 503 avec `Retry-After` et le job passe à `failed`.

## Alternatives écartées

- **Celery :** très répandu, mais lourd (configuration, nombreux modules) pour une seule tâche.
- **RQ :** simple, mais synchrone et lié à pickle pour les messages.
- **Garder `BackgroundTasks` :** suffisant pour une démonstration, mais ne répond pas au critère
  de l'étape C (worker séparé qui charge le modèle une fois).
- **File dans PostgreSQL (`SELECT … FOR UPDATE SKIP LOCKED`) :** évite Redis, mais la feuille de
  route prévoit Redis, utile aussi plus tard (file du VLM à l'étape I).

## Conséquences

- Un service de plus à faire tourner (Redis), en local (`make redis-up`, port 6380) et en CI.
- La vidéo passe de l'API au worker par un **dossier partagé** (`TA_UPLOAD_DIR`) : même machine
  en local, volume Docker commun à l'étape D. Un worker sur une autre machine demanderait un
  stockage objet (MinIO, S3).
- La reprise suppose **un seul worker** : avec plusieurs, il faudrait enregistrer quel worker
  traite quel job avant de marquer les jobs interrompus.
- arq évolue lentement (0.28.0) ; son utilisation est limitée à `services/queue.py` et
  `worker.py`, ce qui permet d'en changer sans toucher au reste.
