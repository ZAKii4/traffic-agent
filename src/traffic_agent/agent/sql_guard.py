"""Garde-fou SQL lecture seule pour l'Agent IA (défense en profondeur, ADR 0002).

Deux niveaux de protection :
1. Validation syntaxique stricte avant exécution (uniquement SELECT/WITH, zéro mot-clé d'écriture
   ou d'administration, liste blanche de tables, LIMIT obligatoire) ;
2. Exécution dans une transaction PostgreSQL forcée à `READ ONLY` avec `statement_timeout`.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

ALLOWED_TABLES = frozenset({"jobs", "crossing_events", "incidents", "law_chunks"})

_FORBIDDEN_KEYWORDS = re.compile(
    r"\b("
    r"insert|update|delete|drop|alter|truncate|create|grant|revoke|copy|"
    r"execute|exec|call|vacuum|merge|lock|set|reset|show|do|listen|notify|"
    r"pg_sleep|pg_read_file|pg_ls_dir|pg_terminate_backend|lo_import|lo_export"
    r")\b",
    re.IGNORECASE,
)
_LINE_COMMENT = re.compile(r"--[^\n]*")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.DOTALL)
_TABLE_REF = re.compile(r"\b(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_.\"]*)", re.IGNORECASE)
_LIMIT_RE = re.compile(r"\blimit\s+(\d+)\b", re.IGNORECASE)


class SqlSafetyError(ValueError):
    """Requête SQL refusée par le garde-fou lecture seule."""


def validate_readonly_sql(sql: str, *, max_limit: int = 100) -> str:
    """Valide une requête SQL et garantit qu'elle est strictement en lecture seule et bornée."""
    cleaned = _BLOCK_COMMENT.sub(" ", _LINE_COMMENT.sub(" ", sql)).strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if not cleaned:
        raise SqlSafetyError("Requête SQL vide")
    if ";" in cleaned:
        raise SqlSafetyError("Requêtes multiples interdites")
    if not re.match(r"^(select|with)\b", cleaned, re.IGNORECASE):
        raise SqlSafetyError("Seules les requêtes SELECT / WITH sont autorisées")
    if match := _FORBIDDEN_KEYWORDS.search(cleaned):
        raise SqlSafetyError(f"Mot-clé SQL interdit : {match.group(1).upper()}")

    for table_match in _TABLE_REF.finditer(cleaned):
        raw_table = table_match.group(1).replace('"', "").lower()
        table_name = raw_table.split(".")[-1]
        if raw_table.startswith(("pg_", "information_schema.")):
            raise SqlSafetyError(f"Accès interdit à la table système : {raw_table}")
        if table_name not in ALLOWED_TABLES:
            raise SqlSafetyError(f"Table non autorisée : {raw_table}")

    limit_match = _LIMIT_RE.search(cleaned)
    if limit_match is None:
        cleaned = f"{cleaned} LIMIT {max_limit}"
    elif int(limit_match.group(1)) > max_limit:
        raise SqlSafetyError(f"LIMIT supérieur au plafond autorisé ({max_limit})")

    return cleaned


def execute_readonly_query(
    session: Session,
    sql: str,
    *,
    timeout_ms: int = 5000,
    max_rows: int = 100,
) -> list[dict[str, Any]]:
    """Exécute une requête validée dans une transaction PostgreSQL `READ ONLY` bornée en temps."""
    safe_sql = validate_readonly_sql(sql, max_limit=max_rows)
    with session.begin_nested():
        session.execute(text("SET LOCAL TRANSACTION READ ONLY"))
        session.execute(text(f"SET LOCAL statement_timeout = '{int(timeout_ms)}ms'"))
        result = session.execute(text(safe_sql))
        return [dict(row) for row in result.mappings().all()]
