"""Client HTTP typé pour consommer l'API Traffic Agent depuis l'interface Streamlit."""

from __future__ import annotations

from typing import Any

import httpx

from traffic_agent.api.schemas import (
    AgentAskOut,
    CameraListOut,
    CameraOut,
    CountResponse,
    EventPageOut,
    Health,
    IncidentOut,
    IncidentPageOut,
    JobOut,
    JobPageOut,
    ReadyOut,
    Token,
    TrafficStatsOut,
    VideoAccepted,
)


class ApiError(Exception):
    """Erreur renvoyée par l'API (format RFC 9457 ou erreur HTTP)."""

    def __init__(
        self,
        status_code: int,
        detail: str,
        request_id: str | None = None,
        retry_after: str | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.request_id = request_id
        self.retry_after = retry_after


def _clean_params(raw: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in raw.items() if v is not None and v != ""}


class TrafficApiClient:
    """Façade synchrone autour des routes FastAPI, avec gestion du jeton JWT."""

    def __init__(
        self,
        base_url: str,
        token: str | None = None,
        timeout: float = 30.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(base_url=self.base_url, timeout=timeout)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _headers(self) -> dict[str, str]:
        if not self.token:
            return {}
        return {"Authorization": f"Bearer {self.token}"}

    def _check(self, response: httpx.Response) -> None:
        if response.is_success:
            return
        detail = response.reason_phrase or f"Erreur HTTP {response.status_code}"
        request_id: str | None = response.headers.get("X-Request-ID")
        try:
            body = response.json()
        except ValueError:
            body = None
        if isinstance(body, dict):
            if isinstance(body.get("detail"), str):
                detail = body["detail"]
            if isinstance(body.get("request_id"), str):
                request_id = body["request_id"]
        raise ApiError(
            status_code=response.status_code,
            detail=detail,
            request_id=request_id,
            retry_after=response.headers.get("Retry-After"),
        )

    def health(self) -> Health:
        r = self._client.get("/health")
        self._check(r)
        return Health.model_validate(r.json())

    def ready(self) -> ReadyOut:
        """Retourne l'état des composants, même si /ready répond 503 (not_ready)."""
        r = self._client.get("/ready")
        if r.status_code in (200, 503):
            return ReadyOut.model_validate(r.json())
        self._check(r)
        return ReadyOut.model_validate(r.json())

    def login(self, username: str, password: str) -> str:
        r = self._client.post(
            "/api/v1/auth/token",
            data={"username": username, "password": password},
        )
        self._check(r)
        token = Token.model_validate(r.json()).access_token
        self.token = token
        return token

    def list_cameras(self) -> CameraListOut:
        r = self._client.get("/api/v1/cameras", headers=self._headers())
        self._check(r)
        return CameraListOut.model_validate(r.json())

    def get_camera(self, camera_id: str) -> CameraOut:
        r = self._client.get(f"/api/v1/cameras/{camera_id}", headers=self._headers())
        self._check(r)
        return CameraOut.model_validate(r.json())

    def count_image(self, filename: str, data: bytes, content_type: str) -> CountResponse:
        r = self._client.post(
            "/api/v1/count/image",
            files={"file": (filename, data, content_type)},
            headers=self._headers(),
        )
        self._check(r)
        return CountResponse.model_validate(r.json())

    def upload_video(
        self,
        filename: str,
        data: bytes,
        content_type: str,
        camera_id: str,
        recorded_at: str | None = None,
    ) -> VideoAccepted:
        form: dict[str, str] = {"camera_id": camera_id}
        if recorded_at:
            form["recorded_at"] = recorded_at
        r = self._client.post(
            "/api/v1/videos",
            files={"file": (filename, data, content_type)},
            data=form,
            headers=self._headers(),
        )
        self._check(r)
        return VideoAccepted.model_validate(r.json())

    def list_jobs(
        self,
        camera_id: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> JobPageOut:
        params = _clean_params(
            {"camera_id": camera_id, "status": status, "limit": limit, "offset": offset}
        )
        r = self._client.get("/api/v1/jobs", params=params, headers=self._headers())
        self._check(r)
        return JobPageOut.model_validate(r.json())

    def get_job(self, job_id: str) -> JobOut:
        r = self._client.get(f"/api/v1/jobs/{job_id}", headers=self._headers())
        self._check(r)
        return JobOut.model_validate(r.json())

    def list_events(
        self,
        *,
        camera_id: str | None = None,
        line_id: str | None = None,
        direction: str | None = None,
        class_name: str | None = None,
        start: str | None = None,
        end: str | None = None,
        job_id: str | None = None,
        all_runs: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> EventPageOut:
        params = _clean_params(
            {
                "camera_id": camera_id,
                "line_id": line_id,
                "direction": direction,
                "class_name": class_name,
                "start": start,
                "end": end,
                "job_id": job_id,
                "all_runs": "true" if all_runs else "false",
                "limit": limit,
                "offset": offset,
            }
        )
        r = self._client.get("/api/v1/events", params=params, headers=self._headers())
        self._check(r)
        return EventPageOut.model_validate(r.json())

    def export_events_csv(
        self,
        *,
        camera_id: str | None = None,
        line_id: str | None = None,
        direction: str | None = None,
        class_name: str | None = None,
        start: str | None = None,
        end: str | None = None,
        job_id: str | None = None,
        all_runs: bool = False,
        limit: int = 10000,
    ) -> bytes:
        params = _clean_params(
            {
                "camera_id": camera_id,
                "line_id": line_id,
                "direction": direction,
                "class_name": class_name,
                "start": start,
                "end": end,
                "job_id": job_id,
                "all_runs": "true" if all_runs else "false",
                "limit": limit,
            }
        )
        r = self._client.get("/api/v1/events/export", params=params, headers=self._headers())
        self._check(r)
        return r.content

    def get_stats(
        self,
        *,
        camera_id: str | None = None,
        line_id: str | None = None,
        direction: str | None = None,
        class_name: str | None = None,
        start: str | None = None,
        end: str | None = None,
        job_id: str | None = None,
        all_runs: bool = False,
        bucket: str | None = None,
    ) -> TrafficStatsOut:
        params = _clean_params(
            {
                "camera_id": camera_id,
                "line_id": line_id,
                "direction": direction,
                "class_name": class_name,
                "start": start,
                "end": end,
                "job_id": job_id,
                "all_runs": "true" if all_runs else "false",
                "bucket": bucket,
            }
        )
        r = self._client.get("/api/v1/stats", params=params, headers=self._headers())
        self._check(r)
        return TrafficStatsOut.model_validate(r.json())

    def list_incidents(
        self,
        *,
        camera_id: str | None = None,
        rule_type: str | None = None,
        severity: str | None = None,
        vlm_status: str | None = None,
        start: str | None = None,
        end: str | None = None,
        job_id: str | None = None,
        all_runs: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> IncidentPageOut:
        params = _clean_params(
            {
                "camera_id": camera_id,
                "rule_type": rule_type,
                "severity": severity,
                "vlm_status": vlm_status,
                "start": start,
                "end": end,
                "job_id": job_id,
                "all_runs": "true" if all_runs else "false",
                "limit": limit,
                "offset": offset,
            }
        )
        r = self._client.get("/api/v1/incidents", params=params, headers=self._headers())
        self._check(r)
        return IncidentPageOut.model_validate(r.json())

    def get_incident(self, incident_id: int) -> IncidentOut:
        r = self._client.get(f"/api/v1/incidents/{incident_id}", headers=self._headers())
        self._check(r)
        return IncidentOut.model_validate(r.json())

    def ask_agent(
        self,
        question: str,
        *,
        camera_id: str | None = None,
        start: str | None = None,
        end: str | None = None,
        top_k_law: int = 3,
    ) -> AgentAskOut:
        payload = _clean_params(
            {
                "question": question,
                "camera_id": camera_id,
                "start": start,
                "end": end,
                "top_k_law": top_k_law,
            }
        )
        r = self._client.post("/api/v1/agent/ask", json=payload, headers=self._headers())
        self._check(r)
        return AgentAskOut.model_validate(r.json())
