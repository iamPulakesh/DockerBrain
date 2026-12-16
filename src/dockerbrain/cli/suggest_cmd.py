"""suggest command."""

from __future__ import annotations

import click


@click.command("suggest")
@click.option(
    "--container",
    "-c",
    default=None,
    help="Target a specific container (default: all).",
)
@click.option(
    "--window",
    "-w",
    default=30,
    show_default=True,
    type=click.IntRange(min=1),
    help="Minutes of metric history to include.",
)
@click.option(
    "--dockerfile",
    "-f",
    default=None,
    type=click.Path(exists=True),
    help="Analyze a Dockerfile (or the folder it is in) instead of containers.",
)
@click.option("--last", is_flag=True, help="Show the previous suggestion again.")
def ai_suggest(
    container: str | None, window: int, dockerfile: str | None, last: bool
) -> None:
    """Get optimization suggestions for Dockerfiles and containers.

    Two modes:

    \b
      1. Container mode (default):
         Sends the state of your containers, plus the metrics that
         `dockerb monitor` recorded in the last --window minutes.
      2. Dockerfile mode (--dockerfile PATH):
         Sends the Dockerfile and asks for overall improvements.

    Requires an LLM API key (run `dockerb init`). Values that look like
    passwords or keys are masked before anything is sent.
    """
    from dockerbrain.advisor.service import run_ai_suggest, show_last_suggestion

    if container and dockerfile:
        raise click.UsageError("Use either --container or --dockerfile, not both.")
    if last:
        show_last_suggestion()
        return

    run_ai_suggest(
        container_name=container,
        window_minutes=window,
        dockerfile_path=dockerfile,
    )
