"""CLI entry point — assembles all subcommands."""

import atexit
import errno
import os
import sys
import threading

import click

from dockerbrain import __version__

# Commands that run long enough to look for a new release in the background.
_LONG_RUNNING = ("monitor", "suggest")


def _upgrade_command() -> str:
    """The upgrade command that matches how this copy was installed."""
    from pathlib import Path

    parts = Path(sys.prefix).parts
    if "uv" in parts and "tools" in parts:
        return "uv tool upgrade dockerbrain"
    return "pip install --upgrade dockerbrain"


def _make_output_safe() -> None:
    """Never crash on a character the output cannot show.

    On Windows, piped output uses a legacy encoding that lacks characters such as
    arrows, which AI answers often contain.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def _is_closed_pipe(exc: OSError) -> bool:
    """Windows reports writing to a closed pipe as EINVAL rather than EPIPE."""
    codes = (errno.EPIPE, errno.EINVAL) if sys.platform == "win32" else (errno.EPIPE,)
    return exc.errno in codes and not sys.stdout.isatty()


def _schedule_update_notice(command: str) -> None:
    """Show a notice on exit if a newer release is known; refresh that knowledge if old."""
    from dockerbrain.cli.update_check import read_cache, refresh_cache

    latest, stale = read_cache()
    if latest:
        atexit.register(_print_update_notice, latest)
    if stale and command in _LONG_RUNNING:
        # Delayed, so it does not compete with the command's own startup.
        timer = threading.Timer(3.0, refresh_cache)
        timer.daemon = True
        timer.start()


def _print_update_notice(latest: str) -> None:
    from rich.console import Console

    console = Console(stderr=True)
    console.print(
        f"\n[bold yellow]Notice:[/] A new release of DockerBrain is available! ([red]{__version__}[/] -> [green]{latest}[/])"
    )
    console.print(f"[dim]To update, run:[/] [cyan]{_upgrade_command()}[/]\n")


def print_version(ctx: click.Context, _param: click.Parameter, value: bool) -> None:
    """Print version with build metadata and exit."""
    if not value or ctx.resilient_parsing:
        return
    import platform

    click.echo(
        f"dockerbrain v{__version__} "
        f"(Python {platform.python_version()}, {platform.system()} {platform.machine()})"
    )
    ctx.exit()


class _HiddenHelpCommand(click.Command):
    """A Click Command that hides the built-in --help from the options list."""

    def get_params(self, ctx: click.Context) -> list:
        params = super().get_params(ctx)
        for p in params:
            if isinstance(p, click.Option) and p.name == "help":
                p.hidden = True
        return params


class _HiddenHelpGroup(click.Group):
    """A Click Group whose subcommands all use HiddenHelpCommand."""

    command_class = _HiddenHelpCommand

    def invoke(self, ctx: click.Context):
        _make_output_safe()
        if ctx.invoked_subcommand is not None:
            _schedule_update_notice(ctx.invoked_subcommand)
        try:
            return super().invoke(ctx)
        except OSError as exc:
            if not _is_closed_pipe(exc):
                raise
            # The reader (for example `| head`) has what it wanted; end quietly.
            sys.stdout = open(os.devnull, "w")
            ctx.exit(0)


_LAZY_COMMANDS: dict[str, tuple[str, str]] = {
    "monitor": ("dockerbrain.cli.monitor_cmd", "monitor"),
    "suggest": ("dockerbrain.cli.suggest_cmd", "ai_suggest"),
    "template": ("dockerbrain.cli.template_cmd", "template"),
    "init": ("dockerbrain.cli.config_cmd", "init"),
    "config": ("dockerbrain.cli.config_cmd", "config"),
    "env": ("dockerbrain.cli.config_cmd", "env"),
}


class _LazyGroup(_HiddenHelpGroup):
    """A Click Group that lazy loads commands to improve startup time."""

    def list_commands(self, ctx: click.Context) -> list[str]:
        return sorted(_LAZY_COMMANDS.keys())

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        if cmd_name not in _LAZY_COMMANDS:
            return None
        mod_name, func_name = _LAZY_COMMANDS[cmd_name]
        import importlib

        mod = importlib.import_module(mod_name)
        return getattr(mod, func_name)


@click.group(
    cls=_LazyGroup, add_help_option=False, context_settings={"help_option_names": ["-h", "--help"]}
)
@click.option(
    "--help",
    "-h",
    is_flag=True,
    is_eager=True,
    expose_value=False,
    hidden=True,
    callback=lambda ctx, param, value: (
        (click.echo(ctx.get_help(), color=ctx.color) or ctx.exit()) if value else None
    ),
)
@click.option(
    "--version",
    is_flag=True,
    callback=print_version,
    expose_value=False,
    is_eager=True,
    help="Check DockerBrain version.",
)
def cli() -> None:
    """Monitor, debug and optimize your Docker containers.

    \b
    New here?
      dockerb monitor    Open the live dashboard (no setup needed)
      dockerb init       Set up AI features
      dockerb env        Check that everything works
    """
