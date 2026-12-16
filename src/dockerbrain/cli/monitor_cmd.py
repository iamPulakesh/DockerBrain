"""monitor command."""

from __future__ import annotations

import click


@click.command()
@click.option(
    "--interval",
    "-i",
    default=None,
    type=click.IntRange(min=1),
    help="Polling interval in seconds (default: from config, or 1).",
)
@click.option(
    "--duration",
    "-d",
    default=None,
    type=click.IntRange(min=1),
    help="Total seconds to monitor (default: unlimited).",
)
def monitor(interval: int | None, duration: int | None) -> None:
    """Open the live container dashboard."""
    import gc

    from dockerbrain.config.settings import load_monitor_config
    from dockerbrain.docker_client.quick import ContainerPreview
    from dockerbrain.ui.cli import console
    from dockerbrain.ui.early_screen import EarlyScreen

    if not console.is_interactive():
        raise click.ClickException(
            "The dashboard needs an interactive terminal, so it cannot be piped or redirected."
        )

    config = load_monitor_config()
    if interval:
        config.interval = interval

    screen = EarlyScreen()
    screen.open()
    try:
        preview = ContainerPreview(on_ready=screen.show)
        # The slow import. The containers are fetched and drawn while it runs.
        from dockerbrain.ui.dashboard.app import DockerBrainMonitor

        app = DockerBrainMonitor(config=config, duration=duration, preview=preview.result)
        gc.enable()  # turned off while loading, see __main__.py
        screen.hand_over()
        app.run()
    finally:
        screen.close()
