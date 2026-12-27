"""Interface web Streamlit pour Traffic Agent (étape F).

Lancement recommandé : `uv run traffic-agent ui` (ou `make ui` / `.\\scripts\\dev.ps1 ui`).
"""

from __future__ import annotations

import os
from typing import Any

import httpx
import streamlit as st

from traffic_agent.api.schemas import CameraOut, JobOut, ReadyOut
from traffic_agent.config import LineConfig
from traffic_agent.ui.client import ApiError, TrafficApiClient
from traffic_agent.ui.drawing import camera_lines_to_yaml, draw_camera_lines, draw_detections

DEFAULT_API_URL = "http://127.0.0.1:8000"
VIDEO_MIME_TYPES: dict[str, str] = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
}


def _client(api_url: str, token: str | None) -> TrafficApiClient:
    return TrafficApiClient(api_url, token=token)


def _format_error(exc: Exception) -> str:
    if isinstance(exc, ApiError):
        extra = f" (réessayer dans {exc.retry_after} s)" if exc.retry_after else ""
        ref = f" [req: {exc.request_id}]" if exc.request_id else ""
        return f"Erreur API {exc.status_code} : {exc.detail}{extra}{ref}"
    if isinstance(exc, httpx.HTTPError):
        return f"API injoignable : {exc}"
    return str(exc)


def _render_readiness(api_url: str) -> None:
    st.subheader("État du service")
    client = _client(api_url, token=None)
    try:
        ready: ReadyOut = client.ready()
    except Exception as exc:
        st.error(f"API hors ligne ({_format_error(exc)})")
        return
    finally:
        client.close()

    if ready.status == "ready":
        st.success("API prête (`/ready` = 200)")
    else:
        st.warning("API dégradée (`/ready` = 503)")

    labels = {"model": "Modèle", "database": "PostgreSQL", "queue": "File Redis"}
    icons = {"ok": "🟢", "disabled": "🟡", "unavailable": "🔴"}
    for key, state in ready.checks.items():
        st.caption(f"{icons.get(state, '⚪')} {labels.get(key, key)} : `{state}`")


def _render_sidebar() -> tuple[str, str | None]:
    default_url = os.environ.get("TA_API_URL", DEFAULT_API_URL)
    with st.sidebar:
        st.title("🚗 Traffic Agent")
        api_url = st.text_input(
            "URL de l'API",
            value=str(st.session_state.get("api_url", default_url)),
            help="Exemple : http://127.0.0.1:8000 (ou http://api:8000 dans Docker).",
        ).strip()
        st.session_state["api_url"] = api_url or default_url

        st.divider()
        _render_readiness(st.session_state["api_url"])
        st.divider()

        token: str | None = st.session_state.get("jwt_token")
        if token:
            username = st.session_state.get("username", "admin")
            st.success(f"Connecté en tant que **{username}**")
            if st.button("Se déconnecter", use_container_width=True):
                st.session_state.pop("jwt_token", None)
                st.session_state.pop("username", None)
                st.rerun()
        else:
            st.subheader("Connexion")
            with st.form("login_form"):
                username = st.text_input("Utilisateur", value="admin")
                password = st.text_input("Mot de passe", type="password")
                submitted = st.form_submit_button("Se connecter", use_container_width=True)
            if submitted:
                client = _client(st.session_state["api_url"], token=None)
                try:
                    jwt_token = client.login(username, password)
                except Exception as exc:
                    st.error(_format_error(exc))
                else:
                    st.session_state["jwt_token"] = jwt_token
                    st.session_state["username"] = username
                    st.rerun()
                finally:
                    client.close()

    return str(st.session_state["api_url"]), st.session_state.get("jwt_token")


def _render_image_tab(api_url: str, token: str) -> None:
    st.subheader("Comptage de véhicules sur une image")
    uploaded = st.file_uploader(
        "Choisir une image (JPEG ou PNG)",
        type=["jpg", "jpeg", "png"],
        key="image_uploader",
    )
    if uploaded is None:
        st.info("Importez une image pour détecter et compter les véhicules.")
        return

    raw_bytes = uploaded.getvalue()
    content_type = uploaded.type or "image/png"
    if st.button("Analyser l'image", type="primary"):
        client = _client(api_url, token)
        try:
            with st.spinner("Inférence en cours..."):
                result = client.count_image(uploaded.name, raw_bytes, content_type)
            annotated = draw_detections(raw_bytes, result.detections)
        except Exception as exc:
            st.error(_format_error(exc))
            return
        finally:
            client.close()

        cols = st.columns(max(1, min(4, 1 + len(result.by_class))))
        cols[0].metric("Total véhicules", result.total)
        for idx, (cls, count) in enumerate(sorted(result.by_class.items()), start=1):
            cols[idx % len(cols)].metric(cls, count)

        col_orig, col_ann = st.columns(2)
        col_orig.image(raw_bytes, caption="Image originale", use_container_width=True)
        col_ann.image(annotated, caption="Détections YOLO26", use_container_width=True)

        if result.detections:
            rows = [
                {
                    "Classe": d.class_name,
                    "Confiance": round(d.confidence, 3),
                    "x1": round(d.box[0], 1),
                    "y1": round(d.box[1], 1),
                    "x2": round(d.box[2], 1),
                    "y2": round(d.box[3], 1),
                }
                for d in result.detections
            ]
            st.dataframe(rows, use_container_width=True, hide_index=True)


def _render_job_details(job: JobOut) -> None:
    st.markdown(f"**Job** `{job.id}` — Caméra `{job.camera_id}` — Statut : **{job.status}**")
    c1, c2, c3 = st.columns(3)
    c1.metric("Statut", job.status)
    c2.metric("Passages comptés", job.total)
    pct = job.progress.percent
    c3.metric("Progression", f"{pct:.1f} %" if pct is not None else "—")
    if pct is not None:
        st.progress(min(1.0, max(0.0, pct / 100.0)))
    if job.error:
        st.error(f"Erreur : {job.error}")
    if job.totals:
        rows = [
            {
                "Ligne": t.line_id,
                "Sens": t.direction,
                "Classe": t.class_name,
                "Nombre": t.count,
            }
            for t in job.totals
        ]
        st.dataframe(rows, use_container_width=True, hide_index=True)


def _render_video_tab(api_url: str, token: str, cameras: list[CameraOut]) -> None:
    st.subheader("Envoi de vidéo et suivi des traitements")
    camera_ids = [c.id for c in cameras]
    if not camera_ids:
        st.warning("Aucune caméra disponible depuis `/api/v1/cameras`.")
        return

    with st.form("video_upload_form"):
        selected_camera = st.selectbox("Caméra", camera_ids)
        recorded_at = st.text_input(
            "Date/heure de début (ISO 8601 avec fuseau, facultatif)",
            placeholder="2026-12-25T08:00:00+01:00",
        ).strip()
        video_file = st.file_uploader(
            "Vidéo à analyser (MP4, MOV, MKV, AVI)",
            type=["mp4", "mov", "mkv", "avi"],
        )
        send_clicked = st.form_submit_button("Envoyer au worker", type="primary")

    if send_clicked:
        if video_file is None:
            st.warning("Veuillez sélectionner un fichier vidéo.")
        else:
            suffix = (
                "." + video_file.name.rsplit(".", 1)[-1].lower() if "." in video_file.name else ""
            )
            content_type = VIDEO_MIME_TYPES.get(suffix, video_file.type or "video/mp4")
            client = _client(api_url, token)
            try:
                accepted = client.upload_video(
                    video_file.name,
                    video_file.getvalue(),
                    content_type,
                    selected_camera,
                    recorded_at=recorded_at or None,
                )
            except Exception as exc:
                st.error(_format_error(exc))
            else:
                st.session_state["active_job_id"] = str(accepted.job_id)
                st.success(f"Vidéo acceptée (202) — Job `{accepted.job_id}` mis en file.")
            finally:
                client.close()

    active_job_id: str | None = st.session_state.get("active_job_id")
    if active_job_id:
        st.divider()
        col_title, col_btn = st.columns([4, 1])
        col_title.markdown("#### Suivi du job actif")
        if col_btn.button("Actualiser", key="refresh_active_job", use_container_width=True):
            st.rerun()
        client = _client(api_url, token)
        try:
            job = client.get_job(active_job_id)
        except Exception as exc:
            st.error(_format_error(exc))
        else:
            _render_job_details(job)
        finally:
            client.close()

    st.divider()
    st.markdown("#### Historique des jobs")
    f_col1, f_col2, f_col3 = st.columns([2, 2, 1])
    cam_filter = f_col1.selectbox("Filtrer par caméra", ["Toutes", *camera_ids], key="jobs_cam")
    status_filter = f_col2.selectbox(
        "Filtrer par statut", ["Tous", "pending", "running", "done", "failed"], key="jobs_status"
    )
    if f_col3.button("Rafraîchir", key="refresh_jobs_list", use_container_width=True):
        st.rerun()

    client = _client(api_url, token)
    try:
        page = client.list_jobs(
            camera_id=None if cam_filter == "Toutes" else cam_filter,
            status=None if status_filter == "Tous" else status_filter,
            limit=50,
        )
    except Exception as exc:
        st.error(_format_error(exc))
        return
    finally:
        client.close()

    st.caption(f"{page.total} job(s) trouvé(s)")
    if page.items:
        rows = [
            {
                "ID": str(j.id),
                "Caméra": j.camera_id,
                "Statut": j.status,
                "Passages": j.total,
                "Progression (%)": j.progress.percent,
                "Créé le": j.created_at.isoformat(),
                "Erreur": j.error or "",
            }
            for j in page.items
        ]
        st.dataframe(rows, use_container_width=True, hide_index=True)
        chosen = st.selectbox(
            "Inspecter un job de l'historique",
            [str(j.id) for j in page.items],
            key="inspect_job_select",
        )
        if st.button("Afficher ce job", key="inspect_job_btn"):
            st.session_state["active_job_id"] = chosen
            st.rerun()


def _render_analytics_tab(api_url: str, token: str, cameras: list[CameraOut]) -> None:
    st.subheader("Tableau de bord trafic & export CSV")
    camera_ids = [c.id for c in cameras]

    c1, c2, c3, c4 = st.columns(4)
    cam = c1.selectbox("Caméra", ["Toutes", *camera_ids], key="stats_cam")
    direction = c2.selectbox("Sens", ["Tous", "in", "out"], key="stats_dir")
    class_name = c3.selectbox(
        "Classe", ["Toutes", "car", "truck", "bus", "motorcycle", "bicycle"], key="stats_cls"
    )
    bucket = c4.selectbox("Série temporelle", ["Aucune", "hour", "day"], key="stats_bucket")

    p1, p2, p3 = st.columns([2, 2, 1])
    start = p1.text_input("Début (ISO avec fuseau)", placeholder="2026-12-22T00:00:00Z").strip()
    end = p2.text_input("Fin exclue (ISO avec fuseau)", placeholder="2026-12-23T00:00:00Z").strip()
    all_runs = p3.checkbox("Inclure doublons (`all_runs`)", value=False)

    filters: dict[str, Any] = {
        "camera_id": None if cam == "Toutes" else cam,
        "direction": None if direction == "Tous" else direction,
        "class_name": None if class_name == "Toutes" else class_name,
        "start": start or None,
        "end": end or None,
        "all_runs": all_runs,
    }

    client = _client(api_url, token)
    try:
        stats = client.get_stats(
            **filters,
            bucket=None if bucket == "Aucune" else bucket,
        )
        events_page = client.list_events(**filters, limit=100)
        csv_bytes = client.export_events_csv(**filters)
    except Exception as exc:
        st.error(_format_error(exc))
        return
    finally:
        client.close()

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total passages", stats.total)
    k2.metric("Sens entrant (`in`)", stats.by_direction.get("in", 0))
    k3.metric("Sens sortant (`out`)", stats.by_direction.get("out", 0))
    k4.metric("Exclus sans horodatage", stats.excluded_without_time)

    if stats.series:
        st.markdown("#### Évolution temporelle (UTC)")
        series_rows = [
            {"Tranche (UTC)": item.bucket_start.isoformat(), "Passages": item.count}
            for item in stats.series
        ]
        st.line_chart(series_rows, x="Tranche (UTC)", y="Passages")

    g1, g2 = st.columns(2)
    with g1:
        st.markdown("#### Répartition par classe")
        if stats.by_class:
            cls_rows = [{"Classe": key, "Passages": count} for key, count in stats.by_class.items()]
            st.bar_chart(cls_rows, x="Classe", y="Passages")
        else:
            st.caption("Aucune donnée pour ces filtres.")
    with g2:
        st.markdown("#### Répartition par ligne")
        if stats.by_line:
            line_rows = [{"Ligne": key, "Passages": count} for key, count in stats.by_line.items()]
            st.bar_chart(line_rows, x="Ligne", y="Passages")
        else:
            st.caption("Aucune donnée pour ces filtres.")

    st.divider()
    col_head, col_dl = st.columns([3, 1])
    col_head.markdown(f"#### Derniers passages ({events_page.total} au total)")
    col_dl.download_button(
        "Télécharger CSV",
        data=csv_bytes,
        file_name="events.csv",
        mime="text/csv",
        use_container_width=True,
    )
    if events_page.items:
        event_rows = [
            {
                "ID": e.id,
                "Caméra": e.camera_id,
                "Ligne": e.line_id,
                "Sens": e.direction,
                "Classe": e.class_name,
                "Suivi #": e.tracker_id,
                "Temps vidéo (s)": round(e.video_time_s, 2),
                "Heure UTC": e.occurred_at.isoformat() if e.occurred_at else "",
            }
            for e in events_page.items
        ]
        st.dataframe(event_rows, use_container_width=True, hide_index=True)


def _render_line_editor() -> None:
    st.markdown("#### Éditeur visuel de lignes de comptage (`cameras.yaml`)")
    st.caption(
        "Importez une image de référence d'une caméra, ajustez les coordonnées relatives (0 à 1) "
        "et copiez le bloc YAML validé dans `configs/cameras.yaml`."
    )
    ref_image = st.file_uploader(
        "Image de référence de la caméra (JPEG/PNG)",
        type=["jpg", "jpeg", "png"],
        key="line_editor_image",
    )
    c_id, c_desc, c_stride = st.columns([2, 3, 1])
    camera_id = c_id.text_input("Identifiant caméra", value="nouvelle-camera")
    description = c_desc.text_input("Description", value="Caméra routière")
    stride = int(c_stride.number_input("Stride", min_value=1, max_value=10, value=1))

    col_l1, col_l2 = st.columns(2)
    with col_l1:
        st.markdown("**Ligne 1**")
        l1_id = st.text_input("Nom ligne 1", value="vers_camera")
        l1_x1 = st.slider("x1 (ligne 1)", 0.0, 1.0, 0.05, 0.01)
        l1_y1 = st.slider("y1 (ligne 1)", 0.0, 1.0, 0.75, 0.01)
        l1_x2 = st.slider("x2 (ligne 1)", 0.0, 1.0, 0.45, 0.01)
        l1_y2 = st.slider("y2 (ligne 1)", 0.0, 1.0, 0.75, 0.01)
    with col_l2:
        st.markdown("**Ligne 2**")
        l2_id = st.text_input("Nom ligne 2", value="s_eloigne")
        l2_x1 = st.slider("x1 (ligne 2)", 0.0, 1.0, 0.55, 0.01)
        l2_y1 = st.slider("y1 (ligne 2)", 0.0, 1.0, 0.45, 0.01)
        l2_x2 = st.slider("x2 (ligne 2)", 0.0, 1.0, 0.95, 0.01)
        l2_y2 = st.slider("y2 (ligne 2)", 0.0, 1.0, 0.45, 0.01)

    try:
        lines = [
            LineConfig(id=l1_id.strip(), x1=l1_x1, y1=l1_y1, x2=l1_x2, y2=l1_y2),
            LineConfig(id=l2_id.strip(), x1=l2_x1, y1=l2_y1, x2=l2_x2, y2=l2_y2),
        ]
        yaml_block = camera_lines_to_yaml(camera_id, description, lines, stride=stride)
    except Exception as exc:
        st.error(f"Configuration invalide : {exc}")
        return

    if ref_image is not None:
        try:
            preview = draw_camera_lines(ref_image.getvalue(), lines)
            st.image(preview, caption="Aperçu des lignes de comptage", use_container_width=True)
        except Exception as exc:
            st.error(f"Aperçu impossible : {exc}")

    st.code(yaml_block, language="yaml")
    st.download_button(
        "Télécharger le bloc YAML",
        data=yaml_block.encode("utf-8"),
        file_name=f"{camera_id or 'camera'}.yaml",
        mime="application/x-yaml",
    )


def _render_incidents_tab(api_url: str, token: str, cameras: list[CameraOut]) -> None:
    st.subheader("Alertes & incidents détectés")
    camera_ids = [c.id for c in cameras]

    c1, c2, c3, c4 = st.columns([2, 2, 2, 1])
    cam = c1.selectbox("Caméra", ["Toutes", *camera_ids], key="inc_cam")
    rule_type = c2.selectbox(
        "Type de règle",
        ["Tous", "wrong_way", "congestion", "heavy_vehicle_surge", "camera_silence"],
        key="inc_rule",
    )
    severity = c3.selectbox("Sévérité", ["Toutes", "high", "medium", "low"], key="inc_sev")
    all_runs = c4.checkbox("Doublons", value=False, key="inc_all_runs")

    client = _client(api_url, token)
    try:
        page = client.list_incidents(
            camera_id=None if cam == "Toutes" else cam,
            rule_type=None if rule_type == "Tous" else rule_type,
            severity=None if severity == "Toutes" else severity,
            all_runs=all_runs,
            limit=100,
        )
    except Exception as exc:
        st.error(_format_error(exc))
        return
    finally:
        client.close()

    high_count = sum(1 for item in page.items if item.severity == "high")
    med_count = sum(1 for item in page.items if item.severity == "medium")
    vlm_done = sum(1 for item in page.items if item.vlm_status == "done")

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total incidents", page.total)
    k2.metric("Critiques (high)", high_count)
    k3.metric("Moyens (medium)", med_count)
    k4.metric("Analysés VLM", vlm_done)

    if not page.items:
        st.info("Aucun incident détecté pour ces filtres.")
        return

    rows = [
        {
            "ID": inc.id,
            "Sévérité": inc.severity,
            "Règle": inc.rule_type,
            "Caméra": inc.camera_id,
            "Temps vidéo (s)": round(inc.video_time_s, 2),
            "Heure UTC": inc.occurred_at.isoformat() if inc.occurred_at else "",
            "Résumé": inc.summary,
            "VLM": inc.vlm_status,
        }
        for inc in page.items
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)

    selected_id = st.selectbox(
        "Inspecter un incident",
        [inc.id for inc in page.items],
        key="inspect_incident_id",
    )
    chosen = next((inc for inc in page.items if inc.id == selected_id), None)
    if chosen is not None:
        st.markdown(f"**{chosen.summary}**")
        st.json(chosen.details)
        if chosen.vlm_summary:
            st.success(f"Diagnostic VLM : {chosen.vlm_summary}")
        else:
            st.caption(f"Statut VLM : `{chosen.vlm_status}`")


def _render_agent_tab(api_url: str, token: str, cameras: list[CameraOut]) -> None:
    st.subheader("Assistant IA — Trafic & Code de la Route marocain")
    st.caption(
        "Combine statistiques SQL lecture seule, incidents détectés et recherche vectorielle "
        "(pgvector) sur la Loi 52-05 et la Loi 09-08."
    )
    camera_ids = [c.id for c in cameras]
    c1, c2 = st.columns([2, 1])
    cam = c1.selectbox("Périmètre caméra", ["Toutes", *camera_ids], key="agent_cam")
    top_k = int(c2.number_input("Sources juridiques (top-k)", min_value=1, max_value=10, value=3))

    st.caption("Exemples rapides :")
    presets = [
        "Résume le trafic global par classe et par sens.",
        "Quels incidents critiques ont été détectés ?",
        "Quelle sanction prévoit la loi 52-05 pour circulation à contre-sens ?",
        "Quelles obligations impose la loi 09-08 (CNDP) pour les visages et plaques ?",
    ]
    p_cols = st.columns(2)
    chosen_preset: str | None = None
    for idx, prompt in enumerate(presets):
        if p_cols[idx % 2].button(prompt, key=f"agent_preset_{idx}", use_container_width=True):
            chosen_preset = prompt

    with st.form("agent_ask_form"):
        question_input = st.text_area(
            "Votre question",
            placeholder=(
                "Ex. : Combien de poids lourds sont passés et quelles règles s'appliquent ?"
            ),
            height=80,
        ).strip()
        ask_clicked = st.form_submit_button("Interroger l'Agent IA", type="primary")

    question = chosen_preset or (question_input if ask_clicked else None)
    if question:
        client = _client(api_url, token)
        try:
            with st.spinner("Analyse SQL & recherche pgvector en cours..."):
                res = client.ask_agent(
                    question,
                    camera_id=None if cam == "Toutes" else cam,
                    top_k_law=top_k,
                )
        except Exception as exc:
            st.error(_format_error(exc))
        else:
            history: list[dict[str, Any]] = list(st.session_state.get("agent_history", []))
            history.insert(
                0,
                {
                    "question": question,
                    "answer": res.answer,
                    "intent": res.intent,
                    "provider": res.provider,
                    "sql_used": res.sql_used,
                    "data": res.data,
                    "law_sources": [src.model_dump() for src in res.law_sources],
                },
            )
            st.session_state["agent_history"] = history[:10]
        finally:
            client.close()

    history_items: list[dict[str, Any]] = list(st.session_state.get("agent_history", []))
    for idx, item in enumerate(history_items):
        st.divider()
        st.markdown(f"**Question :** {item['question']}")
        st.caption(f"Intention : `{item['intent']}` | Fournisseur : `{item['provider']}`")
        st.markdown(item["answer"])
        if item["law_sources"]:
            with st.expander(
                f"Références juridiques ({len(item['law_sources'])})", expanded=idx == 0
            ):
                for src in item["law_sources"]:
                    st.markdown(
                        f"- **{src['code_ref']} — {src['article']}** "
                        f"(*{src['title']}*, score `{src['similarity']:.2f}`)"
                    )
        if item["data"] or item["sql_used"]:
            with st.expander("Données vérifiées & SQL lecture seule", expanded=False):
                if item["sql_used"]:
                    st.code(str(item["sql_used"]), language="sql")
                st.json(item["data"])


def _render_cameras_tab(cameras: list[CameraOut]) -> None:
    st.subheader("Caméras configurées")
    for cam in cameras:
        with st.expander(f"📷 {cam.id} — {cam.description or 'Sans description'}", expanded=False):
            st.caption(f"Stride : `{cam.stride}` | Classes COCO : `{cam.classes}`")
            line_rows = [
                {"Ligne": ln.id, "x1": ln.x1, "y1": ln.y1, "x2": ln.x2, "y2": ln.y2}
                for ln in cam.lines
            ]
            st.dataframe(line_rows, use_container_width=True, hide_index=True)

    st.divider()
    _render_line_editor()


def main() -> None:
    st.set_page_config(page_title="Traffic Agent", page_icon="🚗", layout="wide")
    api_url, token = _render_sidebar()

    st.title("Plateforme d'analyse du trafic routier")
    if not token:
        st.info(
            "Connectez-vous dans la barre latérale avec vos identifiants API pour analyser des "
            "images/vidéos et consulter les statistiques."
        )
        _render_line_editor()
        return

    client = _client(api_url, token)
    try:
        cameras = client.list_cameras().items
    except Exception as exc:
        st.error(_format_error(exc))
        cameras = []
    finally:
        client.close()

    tab_image, tab_video, tab_stats, tab_incidents, tab_agent, tab_cameras = st.tabs(
        [
            "📸 Comptage image",
            "🎬 Vidéos & Jobs",
            "📊 Statistiques & CSV",
            "🚨 Alertes & Incidents",
            "🤖 Assistant IA",
            "🎥 Caméras & Lignes",
        ]
    )
    with tab_image:
        _render_image_tab(api_url, token)
    with tab_video:
        _render_video_tab(api_url, token, cameras)
    with tab_stats:
        _render_analytics_tab(api_url, token, cameras)
    with tab_incidents:
        _render_incidents_tab(api_url, token, cameras)
    with tab_agent:
        _render_agent_tab(api_url, token, cameras)
    with tab_cameras:
        _render_cameras_tab(cameras)


if __name__ == "__main__":
    main()
