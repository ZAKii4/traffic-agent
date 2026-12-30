"""Tests de l'interface web moderne (HTML/CSS/JS) et de la commande CLI `traffic-agent ui`."""

from __future__ import annotations

import subprocess
from typing import Any

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from traffic_agent import cli


def test_racine_sert_interface_web_html(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Traffic Agent" in r.text
    assert "/static/app.js" in r.text
    assert "/static/styles.css" in r.text


def test_assets_statiques_servis(client: TestClient) -> None:
    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert "text/css" in css.headers["content-type"]

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "javascript" in js.headers["content-type"]
    assert "/api/v1/auth/token" in js.text


def test_cli_ui_lance_uvicorn(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_run(command: list[str], *, check: bool) -> subprocess.CompletedProcess[bytes]:
        captured["command"] = command
        captured["check"] = check
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    runner = CliRunner()
    result = runner.invoke(cli.app, ["ui", "--host", "0.0.0.0", "--port", "8080", "--no-open"])
    assert result.exit_code == 0
    cmd = captured["command"]
    assert "-m" in cmd and "uvicorn" in cmd
    assert "traffic_agent.api.main:app" in cmd
    assert "--host" in cmd and "0.0.0.0" in cmd
    assert "--port" in cmd and "8080" in cmd
