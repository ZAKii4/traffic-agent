"""Format d'erreur unique de l'API (RFC 9457, application/problem+json)."""

import math
import time
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException

from traffic_agent.api.rate_limit import limiter

PROBLEM_MEDIA_TYPE = "application/problem+json"

# Messages par défaut de FastAPI et Starlette, traduits pour l'utilisateur.
_DEFAULT_DETAILS = {
    "Not authenticated": "Authentification requise",
    "Not Found": "Ressource introuvable",
    "Method Not Allowed": "Méthode non autorisée",
    "There was an error parsing the body": "Corps de requête illisible",
}


class Problem(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    detail: str
    request_id: str | None = None
    errors: list[dict[str, str]] | None = None


def problem_response(
    status: int,
    detail: str,
    headers: Mapping[str, str] | None = None,
    errors: list[dict[str, str]] | None = None,
) -> JSONResponse:
    problem = Problem(
        title=HTTPStatus(status).phrase,
        status=status,
        detail=detail,
        request_id=structlog.contextvars.get_contextvars().get("request_id"),
        errors=errors,
    )
    return JSONResponse(
        problem.model_dump(exclude_none=True),
        status_code=status,
        headers=headers,
        media_type=PROBLEM_MEDIA_TYPE,
    )


def problem_responses(*codes: int) -> dict[int | str, dict[str, Any]]:
    """Déclare dans la documentation Swagger les erreurs possibles d'une route."""
    schema = Problem.model_json_schema()
    return {
        code: {
            "description": HTTPStatus(code).phrase,
            "content": {PROBLEM_MEDIA_TYPE: {"schema": schema}},
        }
        for code in codes
    }


async def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = _DEFAULT_DETAILS.get(str(exc.detail), str(exc.detail))
    return problem_response(exc.status_code, detail, headers=exc.headers)


async def _validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Les valeurs reçues ne sont pas renvoyées : elles peuvent contenir un mot de passe.
    errors = [
        {"field": ".".join(str(part) for part in error["loc"]), "message": error["msg"]}
        for error in exc.errors()
    ]
    return problem_response(422, "Requête invalide : voir « errors »", errors=errors)


async def _rate_limit_error(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    item, keys = request.state.view_rate_limit
    reset_at = limiter.limiter.get_window_stats(item, *keys)[0]
    retry_after = max(1, math.ceil(reset_at - time.time()))
    return problem_response(
        429,
        f"Limite de débit atteinte. Réessayez dans {retry_after} s.",
        headers={"Retry-After": str(retry_after)},
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _http_error)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_error)  # type: ignore[arg-type]
    app.add_exception_handler(RateLimitExceeded, _rate_limit_error)  # type: ignore[arg-type]
