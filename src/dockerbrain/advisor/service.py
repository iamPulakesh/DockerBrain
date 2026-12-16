"""AIAdvisor service — orchestration only, calls llm/ + ui/."""

from __future__ import annotations

import difflib
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from docker.errors import DockerException
from rich.markup import escape

from dockerbrain.advisor.prompts import (
    CONTAINER_SYSTEM_INSTRUCTION,
    DOCKERFILE_SYSTEM_INSTRUCTION,
)
from dockerbrain.config.settings import load_llm_config
from dockerbrain.docker_client.connection import get_client
from dockerbrain.llm import get_provider
from dockerbrain.llm.errors import describe_llm_error, is_retryable
from dockerbrain.llm.redact import redact_secrets
from dockerbrain.storage.metrics_repository import MetricsRepository
from dockerbrain.storage.suggestions_repository import SuggestionsRepository
from dockerbrain.ui.cli.console import get_console
from dockerbrain.ui.cli.panels import print_error_panel, print_header_panel, print_parse_error
from dockerbrain.ui.cli.tables import parse_findings_json, render_findings_table

if TYPE_CHECKING:
    from dockerbrain.monitor.snapshot import ContainerSnapshot

_MAX_RETRIES = 2


class AIAdvisor:
    """Multi-provider AI advisor for container & Dockerfile analysis."""

    def __init__(self) -> None:
        self._config = load_llm_config()
        self._provider = get_provider(self._config)
        self._metrics_repo = MetricsRepository()
        self._suggestions_repo = SuggestionsRepository()

    # -- containers ----------------------------------------------------------

    def _live_snapshots(self) -> dict[str, "ContainerSnapshot"] | None:
        """Current state of every container by name, or None if Docker is unreachable."""
        from dockerbrain.monitor.collector import ContainerMonitor

        try:
            monitor = ContainerMonitor(metrics_repo=self._metrics_repo, client=get_client())
            monitor.poll(store=False)
            time.sleep(0.3)  # CPU usage needs two samples
            return {s.name: s for s in monitor.poll(store=False)}
        except (DockerException, OSError):
            return None

    @staticmethod
    def _history_lines(rows: list[dict], window_minutes: int) -> list[str]:
        cpus = [r["cpu_percent"] for r in rows if r["cpu_percent"] is not None]
        mems = [r["mem_usage_mb"] for r in rows if r["mem_usage_mb"] is not None]
        idle = [r["idle_polls"] for r in rows if r.get("idle_polls")]
        return [
            f"- Avg CPU: {sum(cpus) / len(cpus) if cpus else 0.0:.2f}%",
            f"- Peak CPU: {max(cpus, default=0.0):.2f}%",
            f"- Peak Memory: {max(mems, default=0.0):.1f} MB",
            f"- Data points: {len(rows)} (last {window_minutes} min)",
            f"- Max consecutive idle polls: {max(idle, default=0)}",
        ]

    @staticmethod
    def _live_lines(snap: "ContainerSnapshot", has_history: bool) -> list[str]:
        lines = [
            f"- Status: {snap.status} ({snap.health_label})",
            f"- Restart count: {snap.restart_count}",
            f"- Image: {snap.image_tag}",
        ]
        if snap.status == "running":
            lines.append(
                f"- Memory limit: {snap.mem_limit_mb:.1f} MB"
                if snap.has_mem_limit
                else f"- Memory limit: none set (host has {snap.mem_limit_mb:.0f} MB)"
            )
            if not has_history:
                lines += [
                    f"- Current CPU: {snap.cpu_percent:.2f}%",
                    f"- Current memory: {snap.mem_usage_mb:.1f} MB ({snap.mem_percent:.1f}%)",
                    "- No history recorded, so these are a single reading",
                ]
        return lines

    def _container_sections(self, container_name: str | None, window_minutes: int) -> list[str]:
        """One report section per container, from saved history plus live state."""
        since = (datetime.now(timezone.utc) - timedelta(minutes=window_minutes)).isoformat()
        history: dict[str, list[dict]] = {}
        for row in self._metrics_repo.get_since(since, container=container_name):
            history.setdefault(row["container"], []).append(row)

        live = self._live_snapshots()

        if container_name:
            if container_name not in history and container_name not in (live or {}):
                self._exit_unknown_container(container_name, live)
            names = [container_name]
        elif live is not None:
            # Advice about containers that were already deleted is not useful.
            names = sorted(live)
        else:
            names = sorted(history) or self._metrics_repo.get_all_container_names()

        sections = []
        for name in names:
            rows = history.get(name, [])
            lines = self._history_lines(rows, window_minutes) if rows else []
            snap = (live or {}).get(name)
            if snap:
                lines += self._live_lines(snap, has_history=bool(rows))
            else:
                if rows:
                    lines.append(f"- Memory limit: {rows[-1].get('mem_limit_mb') or 0:.1f} MB")
                else:
                    lines.append("- No metrics available")
                lines.append("- (Live state unavailable)")
            sections.append("\n".join([f"### {name}", *lines, ""]))
        return sections

    @staticmethod
    def _exit_unknown_container(name: str, live: dict | None) -> None:
        console = get_console()
        if live is None:
            console.print(
                f"[red bold]Error:[/] No recorded metrics for '{escape(name)}', "
                "and Docker is not running."
            )
        else:
            console.print(f"[red bold]Error:[/] No container named '{escape(name)}'.")
            close = difflib.get_close_matches(name, live, n=1)
            if close:
                console.print(f"Did you mean [cyan]{close[0]}[/]?")
            elif live:
                console.print(f"[dim]Available: {', '.join(sorted(live))}[/]")
        raise SystemExit(1)

    def _build_container_prompt(
        self,
        container_name: str | None,
        window_minutes: int,
    ) -> str:
        """Build a structured prompt from SQLite history and live container state."""
        return self._container_report(self._container_sections(container_name, window_minutes))

    @staticmethod
    def _container_report(sections: list[str]) -> str:
        return "## Container Metrics Report\n\n" + "\n".join(sections)

    def suggest_for_containers(
        self,
        container_name: str | None = None,
        window_minutes: int = 30,
    ) -> None:
        """Query LLM with container metrics and render the findings."""
        console = get_console()
        with console.status("Reading container metrics..."):
            sections = self._container_sections(container_name, window_minutes)
        if not sections:
            console.print(
                "[yellow]No containers to analyze.[/] Start a container and try again, or "
                "check a Dockerfile with [cyan]dockerb suggest --dockerfile <path>[/]."
            )
            return
        self._ask(
            self._container_report(sections), CONTAINER_SYSTEM_INSTRUCTION, mode="container"
        )

    # -- Dockerfiles ---------------------------------------------------------

    @staticmethod
    def _build_dockerfile_prompt(dockerfile_path: str) -> str:
        """Read a Dockerfile and build a prompt for the LLM."""
        console = get_console()
        path = Path(dockerfile_path)
        if path.is_dir():
            path = path / "Dockerfile"
        if not path.is_file():
            console.print(f"[red bold]Error:[/] File not found: {escape(str(path))}")
            raise SystemExit(1)

        content = path.read_text(encoding="utf-8-sig", errors="replace")
        if not content.strip():
            console.print(f"[red bold]Error:[/] {escape(str(path))} is empty.")
            raise SystemExit(1)
        numbered = "\n".join(
            f"{number} | {line}"
            for number, line in enumerate(redact_secrets(content).splitlines(), 1)
        )

        dockerignore_note = (
            "NOTE: A .dockerignore file already exists in this project — do NOT flag it as missing."
            if (path.parent / ".dockerignore").exists()
            else "NOTE: No .dockerignore file was found in this project."
        )
        return f"## Dockerfile to Optimize\n\n{numbered}\n\n{dockerignore_note}"

    def suggest_for_dockerfile(self, dockerfile_path: str) -> None:
        """Query LLM with a Dockerfile and render the findings."""
        prompt = self._build_dockerfile_prompt(dockerfile_path)
        self._ask(prompt, DOCKERFILE_SYSTEM_INSTRUCTION, mode="dockerfile")

    # -- LLM call ------------------------------------------------------------

    def _ask(
        self, prompt: str, system_instruction: str, mode: Literal["container", "dockerfile"]
    ) -> None:
        """Send the prompt, then render and save the answer. Exits with 1 on failure."""
        console = get_console()
        console.print()
        print_header_panel("DockerBrain", "Suggest")
        console.print()

        answer = self._request(prompt, system_instruction)
        findings = parse_findings_json(answer)
        if findings is None:
            print_parse_error(answer)
            raise SystemExit(1)
        render_findings_table(findings, mode=mode)

        summary = answer[:300].replace("\n", " ").strip()
        if len(answer) > 300:
            summary += "..."
        self._suggestions_repo.store(summary=summary, full_response=answer)

    def _request(self, prompt: str, system_instruction: str) -> str:
        """Return the model's answer, retrying failures that may be temporary."""
        console = get_console()
        attempt = 0
        while True:
            try:
                with console.status(f"Asking {escape(self._config.model)}..."):
                    return "".join(self._provider.stream(prompt, system_instruction))
            except Exception as exc:
                message = describe_llm_error(exc)
                if attempt >= _MAX_RETRIES or not is_retryable(exc):
                    print_error_panel(message, title="Request Failed")
                    raise SystemExit(1) from exc
                attempt += 1
                wait = 2**attempt
                console.print(f"[yellow]{escape(message)} Retrying in {wait}s...[/]")
                time.sleep(wait)


def run_ai_suggest(
    container_name: str | None = None,
    window_minutes: int = 30,
    dockerfile_path: str | None = None,
) -> None:
    """Create an AIAdvisor and run the appropriate suggestion mode."""
    try:
        advisor = AIAdvisor()
    except ValueError as e:
        get_console().print(f"[bold red]Config Error:[/] {escape(str(e))}")
        raise SystemExit(1)

    if dockerfile_path:
        advisor.suggest_for_dockerfile(dockerfile_path)
    else:
        advisor.suggest_for_containers(
            container_name=container_name,
            window_minutes=window_minutes,
        )


def show_last_suggestion() -> None:
    """Show the most recent saved suggestion again, without calling the LLM."""
    console = get_console()
    last = SuggestionsRepository().get_last()
    if last is None:
        console.print("[yellow]No saved suggestions yet.[/] Run [cyan]dockerb suggest[/] first.")
        return
    when = datetime.fromisoformat(last["timestamp"]).astimezone()
    console.print(f"[dim]Suggestion from {when:%Y-%m-%d %H:%M}[/]")
    findings = parse_findings_json(last["full_response"])
    if findings is None:
        print_parse_error(last["full_response"])
        return
    mode = "dockerfile" if findings and "container" not in findings[0] else "container"
    render_findings_table(findings, mode=mode)
