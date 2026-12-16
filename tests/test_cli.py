from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from click.testing import CliRunner
from docker.errors import DockerException

import dockerbrain
from dockerbrain.advisor import service
from dockerbrain.cli import cli
from dockerbrain.cli.update_check import read_cache
from dockerbrain.config.rc_file import read_rc_section
from dockerbrain.config.settings import load_monitor_config
from dockerbrain.llm.errors import MissingAPIKeyError, describe_llm_error, is_retryable
from dockerbrain.llm.redact import redact_secrets
from dockerbrain.monitor.snapshot import ContainerSnapshot
from dockerbrain.ui import early_screen
from dockerbrain.ui.cli.tables import parse_findings_json, render_findings_table


@pytest.fixture()
def run(tmp_path, monkeypatch):
    """Run a dockerb command in an empty folder with an empty home."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr("dockerbrain.cli.update_check.refresh_cache", lambda: None)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)

    def invoke(*args, answers=None):
        monkeypatch.setattr(
            "dockerbrain.ui.cli.console.is_interactive", lambda: answers is not None
        )
        text = "".join(f"{a}\n" for a in answers or [])
        return CliRunner().invoke(cli, list(args), input=text)

    return invoke


def write_rc(tmp_path, text):
    (tmp_path / ".dockerbrain").mkdir(exist_ok=True)
    (tmp_path / ".dockerbrain" / ".dockerbrainrc").write_text(text, encoding="utf-8")


class TestInit:
    def test_guided_setup(self, run):
        result = run("init", answers=["openai", "my-model", "sk-abc#123"])
        assert result.exit_code == 0, result.output
        assert "sk-abc" not in result.output
        assert read_rc_section("llm") == {
            "provider": "openai", "model": "my-model", "api_key": "sk-abc#123",
        }
        assert load_monitor_config().warnings == []

    def test_skipping_the_llm_leaves_it_unset(self, run):
        assert run("init", answers=["skip"]).exit_code == 0
        assert not any(read_rc_section("llm").values())

    def test_update_keeps_key_and_monitor_settings(self, run, tmp_path):
        write_rc(
            tmp_path,
            '[llm]\nprovider="openai"\nmodel="a"\napi_key="k"\nbase_url="http://x/v1"\n'
            "[monitor]\ninterval = 9\n",
        )
        assert run("init", answers=["y", "", "b", ""]).exit_code == 0
        assert read_rc_section("llm") == {
            "provider": "openai", "model": "b", "api_key": "k", "base_url": "http://x/v1",
        }
        assert load_monitor_config().interval == 9

    def test_does_not_overwrite_without_asking(self, run, tmp_path):
        write_rc(tmp_path, '[llm]\nmodel="mine"\n')
        assert run("init").exit_code == 1
        assert run("init", answers=["n"]).exit_code == 0
        assert read_rc_section("llm") == {"model": "mine"}


class TestConfigFile:
    def test_bad_monitor_values_fall_back_with_a_warning(self, run, tmp_path):
        write_rc(tmp_path, "[monitor]\ninterval = fast\nalert_memory_pct = 500\nhistory_days = 3\n")
        cfg = load_monitor_config()
        assert (cfg.interval, cfg.alert_memory_pct, cfg.history_days) == (1, 70, 3)
        assert len(cfg.warnings) == 2

    def test_bom_and_untouched_placeholders(self, run, tmp_path):
        write_rc(tmp_path, '\ufeff[llm]\nprovider = "# choose provider"\nmodel = "m" # note\n')
        assert read_rc_section("llm") == {"provider": "", "model": "m"}


class TestTemplate:
    def test_use_writes_a_real_dockerfile(self, run):
        result = run("template", "use", "fastapi")
        assert result.exit_code == 0, result.output
        assert Path("Dockerfile").read_text().startswith("FROM python")
        assert Path(".dockerignore").exists()

    def test_shortcut_and_bare_command(self, run):
        assert run("template", "go").exit_code == 0
        assert "golang" in Path("Dockerfile").read_text()
        assert "fastapi" in run("template").output

    def test_existing_dockerfile_is_protected(self, run):
        Path("Dockerfile").write_text("mine")
        assert run("template", "use", "go").exit_code == 1
        assert run("template", "use", "go", answers=["n"]).exit_code == 0
        assert Path("Dockerfile").read_text() == "mine"
        assert run("template", "use", "go", "--force").exit_code == 0
        assert Path("Dockerfile").read_text() != "mine"

    def test_typo_gets_a_suggestion(self, run):
        result = run("template", "use", "fastap")
        assert result.exit_code == 1
        assert "fastapi" in result.output


class TestEnvAndMonitor:
    @pytest.fixture(autouse=True)
    def _docker_down(self, monkeypatch):
        def fail():
            raise DockerException("down")

        monkeypatch.setattr("dockerbrain.docker_client.connection.docker.from_env", fail)
        monkeypatch.setattr("dockerbrain.docker_client.quick.quick_get", lambda _: None)

    def test_env_reports_docker_down(self, run):
        result = run("env")
        assert result.exit_code == 1
        assert "Docker is not available" in result.output

    def test_env_reports_docker_running(self, run, monkeypatch):
        monkeypatch.setattr(
            "dockerbrain.docker_client.quick.quick_get", lambda _: {"Version": "99.1"}
        )
        result = run("env")
        assert result.exit_code == 0
        assert "v99.1" in result.output

    def test_monitor_rejects_pipes_and_zero_interval(self, run):
        assert "interactive terminal" in run("monitor").output
        assert run("monitor", "--interval", "0").exit_code == 2


def test_help_version_and_missing_config(run):
    assert "dockerb monitor" in run("-h").output
    assert run("suggest", "-h").exit_code == 0
    assert dockerbrain.__version__ in run("--version").output
    result = run("suggest")
    assert result.exit_code == 1
    assert "dockerb init" in result.output
    assert "No saved suggestions" in run("suggest", "--last").output


def test_dashboard_starts_without_loading_slow_libraries():
    """The screen must appear before the Docker SDK is loaded, which takes over half a second."""
    code = (
        "import sys, dockerbrain.cli, dockerbrain.cli.monitor_cmd, dockerbrain.ui.dashboard.app;"
        "print([m for m in ('docker', 'requests', 'openai', 'anthropic', 'sqlite3') if m in sys.modules])"
    )
    src = str(Path(dockerbrain.__file__).parent.parent)
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, check=True, env={**os.environ, "PYTHONPATH": src},
    )
    assert result.stdout.strip() == "[]"


def test_update_notice_uses_the_cache(run, tmp_path):
    cache = tmp_path / ".dockerbrain" / ".update_check.json"
    assert read_cache() == (None, True)
    cache.parent.mkdir()
    cache.write_text(json.dumps({"last_check": time.time(), "latest_version": "99.0.0"}))
    assert read_cache() == ("99.0.0", False)
    cache.write_text(json.dumps({"last_check": 0, "latest_version": "0.1.0"}))
    assert read_cache() == (None, True)
    cache.write_text("broken")
    assert read_cache() == (None, True)


def test_version_matches_pyproject():
    pyproject = Path(__file__).parent.parent / "pyproject.toml"
    assert f'version = "{dockerbrain.__version__}"' in pyproject.read_text(encoding="utf-8")


class TestSuggest:
    @pytest.fixture()
    def advisor(self, run, tmp_path, monkeypatch):
        write_rc(tmp_path, '[llm]\nprovider="openai"\nmodel="m"\napi_key="k"\n')
        advisor = service.AIAdvisor()
        advisor.calls = []

        def stream(prompt, system):
            advisor.calls.append(prompt)
            yield "[]"

        monkeypatch.setattr(advisor._provider, "stream", stream)
        monkeypatch.setattr(service.time, "sleep", lambda _: None)
        return advisor

    def test_no_containers_means_no_api_call(self, advisor, monkeypatch):
        monkeypatch.setattr(advisor, "_live_snapshots", dict)
        advisor.suggest_for_containers()
        assert advisor.calls == []

    def test_unknown_container_suggests_a_name(self, advisor, monkeypatch, capsys):
        monkeypatch.setattr(
            advisor, "_live_snapshots", lambda: {"web-app": ContainerSnapshot("web-app", "running")}
        )
        with pytest.raises(SystemExit):
            advisor.suggest_for_containers("web-ap")
        assert "web-app" in capsys.readouterr().out
        assert advisor.calls == []

    def test_works_without_history(self, advisor, monkeypatch):
        snap = ContainerSnapshot("web", "running", cpu_percent=42.0, has_mem_limit=False)
        monkeypatch.setattr(advisor, "_live_snapshots", lambda: {"web": snap})
        advisor.suggest_for_containers()
        assert "Current CPU: 42.00%" in advisor.calls[0]
        assert "none set" in advisor.calls[0]

    def test_only_temporary_errors_are_retried(self, advisor, monkeypatch):
        class ApiError(Exception):
            def __init__(self, status):
                self.status_code = status

        for status, expected in ((401, 1), (503, 3)):
            attempts = []

            def stream(*_):
                attempts.append(1)
                raise ApiError(status)

            monkeypatch.setattr(advisor._provider, "stream", stream)
            with pytest.raises(SystemExit) as exit_info:
                advisor._request("p", "s")
            assert exit_info.value.code == 1
            assert len(attempts) == expected

    def test_dockerfile_folder_and_secrets(self, advisor):
        Path("Dockerfile").write_text("FROM x\nENV DB_PASSWORD=hunter2\n")
        prompt = advisor._build_dockerfile_prompt(".")
        assert "1 | FROM x" in prompt
        assert "hunter2" not in prompt


@pytest.mark.parametrize(
    "text",
    [
        "password=SEKRET", "DB_PASSWORD: 'SEKRET'", '"api_key": "SEKRET"', "ENV API_TOKEN SEKRET",
        "postgres://user:SEKRET@db/app", "AUTH_TOKEN=SEKRET", "Authorization: Basic SEKRET",
    ],
)
def test_secrets_are_masked(text):
    assert "SEKRET" not in redact_secrets(text)


@pytest.mark.parametrize(
    "text",
    [
        "ENV PASSWORD=$DB_PASS", "ENV TOKEN=${TOKEN}", "FROM python:3.12", "http://host:8080/path",
        "Basic authentication failed", "GET /api/users 200",
    ],
)
def test_ordinary_text_is_left_alone(text):
    assert redact_secrets(text) == text


def test_findings_parser_accepts_common_variations():
    item = {"line": 1}
    for raw in ('[{"line":1}]', 'Here:\n[{"line":1}]\nDone', '{"findings":[{"line":1}]}', '{"line":1}'):
        assert parse_findings_json(raw) == [item]
    assert parse_findings_json("[]") == []
    assert parse_findings_json('["text"]') is None


def test_brackets_in_findings_are_kept(capsys):
    render_findings_table(
        [{"line": None, "issue": "bad [/app]", "recommendation": "uvicorn[standard]"}], "dockerfile"
    )
    out = capsys.readouterr().out
    assert "[/app]" in out and "[standard]" in out


def test_config_errors_are_explained_and_not_retried():
    error = MissingAPIKeyError("Missing API key")
    assert describe_llm_error(error) == "Missing API key"
    assert not is_retryable(error)


class TestEarlyScreen:
    def test_layout_fits_the_terminal(self):
        snaps = [ContainerSnapshot(f"container-{i}", "running", image_tag="x" * 99) for i in range(50)]
        text = early_screen.render(snaps, width=40, height=10)
        rows = re.findall(r"\x1b\[(\d+);3H\x1b\[[\d;]+m([^\x1b]*)", text)
        assert max(int(row) for row, _ in rows) < 10
        assert max(len(line) for _, line in rows) <= 36
        assert "container-0" in text

    def test_late_containers_are_not_drawn_over_the_dashboard(self, monkeypatch, capsys):
        monkeypatch.setattr(early_screen, "_enable_escape_codes", lambda: True)
        screen = early_screen.EarlyScreen()
        screen.open()
        screen.hand_over()
        capsys.readouterr()
        screen.show([ContainerSnapshot("late", "running")])
        assert capsys.readouterr().out == ""

    def test_terminal_is_restored_after_a_crash(self, run, monkeypatch):
        monkeypatch.setattr(early_screen, "_enable_escape_codes", lambda: True)
        monkeypatch.setattr("dockerbrain.docker_client.quick.quick_get", lambda _: None)

        def crash(*_, **__):
            raise RuntimeError("boom")

        monkeypatch.setattr("dockerbrain.ui.dashboard.app.DockerBrainMonitor", crash)
        result = run("monitor", answers=[])
        assert isinstance(result.exception, RuntimeError)
        assert result.output.endswith("\x1b[?1049l")
