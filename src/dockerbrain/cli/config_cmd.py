"""init, config, and env commands."""

from __future__ import annotations

import click

from dockerbrain.config.settings import VALID_PROVIDERS

_DEFAULT_MODELS = {"openai": "gpt-5.4-mini", "anthropic": "claude-sonnet-5-5"}

_CONFIG_TEMPLATE = """\
# DockerBrain Configuration

# [llm] is only needed for AI features: `dockerb suggest` and Scan Issues in the monitor.
#   provider = "openai"      model examples: "gpt-5.4-mini", "gpt-6.2-sol"
#   provider = "anthropic"   model examples: "claude-sonnet-5-5", "claude-haiku-5-5"

[llm]
provider = "{provider}"
model    = "{model}"
api_key  = "{api_key}"

[monitor]
interval               = {interval}    # Polling interval in seconds
alert_memory_pct       = {alert_memory_pct}   # Memory % above which a container shows WARNING
alert_cpu_idle         = {alert_cpu_idle}  # CPU % below which a container counts as idle
idle_consecutive_polls = {idle_consecutive_polls}    # Idle polls in a row before it shows IDLE
history_days           = {history_days}    # Days of metrics to keep (0 = keep forever)
"""


def _ask_llm_settings(current: dict[str, str]) -> dict[str, str]:
    """Interactively collect provider, model and key. Enter keeps the shown default."""
    provider = click.prompt(
        "LLM provider for AI features (or 'skip')",
        type=click.Choice([*VALID_PROVIDERS, "skip"], case_sensitive=False),
        default=current.get("provider") if current.get("provider") in VALID_PROVIDERS else "skip",
    )
    if provider == "skip":
        return {}

    same_provider = provider == current.get("provider")
    model = click.prompt(
        "Model",
        default=(same_provider and current.get("model")) or _DEFAULT_MODELS[provider],
    )
    old_key = current.get("api_key", "") if same_provider else ""
    api_key = click.prompt(
        "API key (hidden; Enter to " + ("keep the current one)" if old_key else "add it later)"),
        default=old_key,
        hide_input=True,
        show_default=False,
    )
    return {"provider": provider, "model": model.strip(), "api_key": api_key.strip()}


@click.command()
@click.option("--force", "-f", is_flag=True, help="Overwrite an existing config without asking.")
def init(force: bool) -> None:
    """Set up DockerBrain (creates ~/.dockerbrain/.dockerbrainrc).

    Asks for an LLM provider, model and API key. You can skip that: monitoring and
    templates work without it. Existing [monitor] settings are kept.
    """
    from rich.markup import escape

    from dockerbrain.config.rc_file import rc_path, read_rc_section
    from dockerbrain.config.settings import load_monitor_config
    from dockerbrain.ui.cli import console as console_module

    console = console_module.get_console()
    path = rc_path()
    interactive = console_module.is_interactive()

    if path.exists() and not force:
        if not interactive:
            raise click.ClickException(f"{path} already exists. Use --force to overwrite it.")
        if not click.confirm(f"{path} already exists. Update it?", default=False):
            console.print("[dim]Skipped. No changes made.[/]")
            return

    current = read_rc_section("llm")
    llm = _ask_llm_settings(current) if interactive else {}
    monitor = load_monitor_config()

    content = _CONFIG_TEMPLATE.format(
        provider=llm.get("provider", "# openai or anthropic"),
        model=llm.get("model", "# model name"),
        api_key=llm.get("api_key") or "# paste your API key here",
        interval=monitor.interval,
        alert_memory_pct=f"{monitor.alert_memory_pct:g}",
        alert_cpu_idle=f"{monitor.alert_cpu_idle:g}",
        idle_consecutive_polls=monitor.idle_consecutive_polls,
        history_days=monitor.history_days,
    )
    if current.get("base_url") and llm.get("provider") == current.get("provider"):
        content = content.replace("\n\n[monitor]", f'\nbase_url = "{current["base_url"]}"\n\n[monitor]')

    path.parent.mkdir(parents=True, exist_ok=True)
    # Owner-only from the start, because the file holds an API key.
    path.touch(mode=0o600)
    path.chmod(0o600)
    path.write_text(content, encoding="utf-8")

    console.print(f"[green]Saved[/] [bold]{escape(str(path))}[/]")
    if llm.get("api_key"):
        console.print("Next: [cyan]dockerb monitor[/] or [cyan]dockerb suggest[/]")
    else:
        console.print(
            "Next: [cyan]dockerb monitor[/]  "
            "[dim](for AI features, add an API key with[/] [cyan]dockerb config[/][dim])[/]"
        )


@click.command()
def config() -> None:
    """Open the config file in your default editor."""
    import os
    import subprocess
    import sys

    from dockerbrain.config.rc_file import rc_path
    from dockerbrain.ui.cli.console import get_console

    path = rc_path()
    if not path.exists():
        get_console().print("[yellow]Config not found.[/] Run [cyan]dockerb init[/] first.")
        raise SystemExit(1)

    if sys.platform == "darwin" and not (os.environ.get("VISUAL") or os.environ.get("EDITOR")):
        subprocess.run(["open", "-t", str(path)])  # -t: the file has no extension to go by
    else:
        click.edit(filename=str(path))


@click.command()
def env() -> None:
    """Check your environment and configs."""
    import importlib.util
    import sqlite3

    from importlib import metadata

    from rich.panel import Panel
    from rich.text import Text

    from dockerbrain.config.settings import load_llm_config, load_monitor_config
    from dockerbrain.docker_client.quick import quick_get
    from dockerbrain.llm.errors import SDKNotInstalledError
    from dockerbrain.storage import database
    from dockerbrain.ui.cli.console import get_console

    console = get_console()
    lines = Text()
    styles = {"ok": "green", "--": "yellow", "FAIL": "bold red"}

    def add(state: str, label: str, detail: str) -> None:
        lines.append(f"{state:<6}", style=styles[state])
        lines.append(f"{label:<16}", style="bold")
        lines.append(f"{detail}\n")

    docker_ok = True
    version = quick_get("/version")
    if version is None:
        # Not the default local daemon, or not running. The SDK is slower but knows for sure.
        from docker.errors import DockerException

        from dockerbrain.docker_client.connection import explain_docker_error, get_client

        try:
            version = get_client().version()
        except (DockerException, OSError) as exc:
            docker_ok = False
            add("FAIL", "Docker daemon", f"not reachable. {explain_docker_error(exc)}")
    if docker_ok:
        add("ok", "Docker daemon", f"running (v{version.get('Version', '?')})")
    add("ok", "Docker SDK", f"docker-py {metadata.version('docker')}")

    llm_ok = False
    try:
        cfg = load_llm_config()
    except ValueError as exc:
        add("--", "AI features", str(exc))
    else:
        key = cfg.api_key
        add("ok", "LLM", f"{cfg.provider} / {cfg.model}")
        add("ok", "API key", f"{key[:4]}...{key[-4:]}" if len(key) > 12 else "set")
        if importlib.util.find_spec(cfg.provider):
            llm_ok = True
        else:
            add("--", "LLM SDK", str(SDKNotInstalledError(cfg.provider)))

    for warning in load_monitor_config().warnings:
        add("--", "Monitor config", warning)

    db_path = database.DEFAULT_DB_PATH
    if db_path.exists():
        size = f"{db_path.stat().st_size / 1024:,.0f} KB"
        try:
            with database.Database(db_path).session() as conn:
                rows = conn.execute("SELECT COUNT(*) FROM container_metrics").fetchone()[0]
            add("ok", "Metric history", f"{rows:,} rows, {size} ({db_path})")
        except sqlite3.Error as exc:
            add("--", "Metric history", f"cannot be read: {exc} ({db_path})")
    else:
        add("--", "Metric history", "empty. It is recorded while 'dockerb monitor' runs.")

    if not docker_ok:
        status = "[bold red]Docker is not available[/]"
    elif llm_ok:
        status = "[bold green]Everything is ready[/]"
    else:
        status = "[bold yellow]Monitoring is ready; AI features are not set up[/]"
    lines.rstrip()
    console.print(
        Panel(
            lines,
            title="[bold cyan]Environment Check[/]",
            subtitle=status,
            border_style="cyan",
            expand=False,
            padding=(1, 2),
        )
    )
    # AI features are optional, so only a missing Docker counts as a failure.
    raise SystemExit(0 if docker_ok else 1)
