"""Tests de l'application Streamlit (AppTest) et de la commande CLI `traffic-agent ui`."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest
from typer.testing import CliRunner

from traffic_agent import cli
from traffic_agent.ui import app as ui_app


def test_app_demarre_sans_exception_quand_api_hors_ligne(monkeypatch: pytest.MonkeyPatch) -> None:
    # Pointage vers un port fermé : l'UI doit afficher un état hors-ligne sans planter.
    monkeypatch.setenv("TA_API_URL", "http://127.0.0.1:1")
    at = AppTest.from_file(str(Path(ui_app.__file__)), default_timeout=15)
    at.run()
    assert not at.exception
    assert any("Plateforme" in title.value for title in at.title)
    # L'éditeur de lignes hors-ligne génère un bloc YAML par défaut.
    assert any("nouvelle-camera" in code.value for code in at.code)


def test_cli_ui_lance_streamlit_avec_parametres(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_run(
        command: list[str], *, env: dict[str, str], check: bool
    ) -> subprocess.CompletedProcess[bytes]:
        captured["command"] = command
        captured["env"] = env
        captured["check"] = check
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    runner = CliRunner()
    result = runner.invoke(
        cli.app,
        ["ui", "--host", "0.0.0.0", "--port", "8502", "--api-url", "http://api:8000"],
    )
    assert result.exit_code == 0
    cmd = captured["command"]
    assert "-m" in cmd and "streamlit" in cmd and "run" in cmd
    app_arg = cmd[cmd.index("run") + 1]
    assert Path(app_arg).is_file()
    assert "--server.address" in cmd and "0.0.0.0" in cmd
    assert "--server.port" in cmd and "8502" in cmd
    assert "--server.headless" in cmd
    assert captured["env"]["TA_API_URL"] == "http://api:8000"
