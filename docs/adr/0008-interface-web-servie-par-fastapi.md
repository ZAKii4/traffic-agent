# ADR 0008 — Interface web moderne (HTML/CSS/JS) servie par FastAPI plutôt que Streamlit

- **Statut :** accepté (remplace le choix initial Streamlit de l'étape F)
- **Date :** 30/12/2026
- **Étape :** F (Interface utilisateur)

## Contexte

Une première interface Streamlit a été essayée à l'étape F. À l'usage, elle présentait plusieurs
limites ergonomiques et techniques :
- écran d'accueil et navigation peu intuitifs (formulaire de connexion dans la barre latérale,
  jargon technique exposé, rechargement complet à chaque clic) ;
- ajout de 14 paquets Python lourds (`streamlit`, `pandas`, `pyarrow`, `altair`, `pydeck`),
  alourdissant l'image Docker unique et le temps de build ;
- nécessité d'un 6e conteneur Docker et d'un deuxième port (`8501`).

## Décision

Servir une **application web monopage (SPA) moderne en HTML5, CSS3 et JavaScript ES modules**
(`src/traffic_agent/ui/static/`) directement depuis FastAPI :
- `GET /` sert `index.html` ;
- `/static/` sert `styles.css` et `app.js` ;
- toute la logique métier passe par les routes existantes `/api/v1/*` (avec authentification JWT
  et même origine → zéro problème CORS).

L'interface propose :
- un écran de connexion centré avec indicateur d'état `/ready` ;
- 4 vues principales guidées en français sans jargon (**Tableau de bord** avec graphiques SVG
  interactifs et export CSV, **Analyser** Photo sur Canvas & Vidéo avec suivi temps réel,
  **Alertes**, **Assistant IA** façon messagerie) + vue **Caméras** avec éditeur de lignes à la
  souris sur Canvas HTML5.

## Alternatives écartées

- **Garder Streamlit :** moins personnalisable visuellement, surcharge inutile de l'image Docker.
- **React / Vite / Next.js :** excellent pour un grand projet frontend, mais imposerait Node.js et
  une étape de build npm dans `docker/api.Dockerfile` et la CI.

## Conséquences

- **Une seule URL (`http://127.0.0.1:8000`)** pour l'interface web et l'API (`/docs`), aucun
  conteneur supplémentaire dans `docker-compose.yml`.
- **Image Docker allégée** (suppression de `streamlit`, `pandas`, `pyarrow`, `altair`, `pydeck`).
- **Zéro dépendance CDN externe :** l'interface fonctionne intégralement hors-ligne (démonstration
  de soutenance fiable sans accès Internet).
