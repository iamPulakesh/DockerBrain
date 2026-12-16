"""template list + template use commands."""

from __future__ import annotations

import click

_DOCKERIGNORE = """\
.git
.gitignore
.dockerignore
Dockerfile
.env
.env.*
.venv
venv
.idea
.vscode
**/node_modules
**/__pycache__
**/*.pyc
"""


class _TemplateGroup(click.Group):
    """Lets `dockerb template fastapi` work as a shortcut for `template use fastapi`."""

    def resolve_command(self, ctx: click.Context, args: list[str]):
        if args and args[0] not in self.commands and not args[0].startswith("-"):
            args = ["use", *args]
        return super().resolve_command(ctx, args)


@click.group(cls=_TemplateGroup, invoke_without_command=True)
@click.pass_context
def template(ctx: click.Context) -> None:
    """Browse and use curated Dockerfile templates.

    \b
    Examples:
      dockerb template            List all templates
      dockerb template fastapi    Create a Dockerfile for FastAPI
    """
    if ctx.invoked_subcommand is None:
        ctx.invoke(template_list)


@template.command("list")
def template_list() -> None:
    """Show all available Dockerfile templates."""
    from rich.table import Table

    from dockerbrain.templates.registry import TEMPLATES_META
    from dockerbrain.ui.cli.console import get_console

    console = get_console()
    table = Table(
        show_header=True,
        header_style="bold cyan",
        border_style="dim",
        expand=False,
    )
    table.add_column("#", style="dim", width=3)
    table.add_column("Template", style="bold green", no_wrap=True)
    table.add_column("Stack")
    table.add_column("Description")

    for i, (key, tpl) in enumerate(sorted(TEMPLATES_META.items()), 1):
        table.add_row(str(i), key, tpl["name"], tpl["description"])

    console.print()
    console.print(table)
    console.print("\n[dim]Use a template:[/] [cyan]dockerb template use <name>[/]\n")


@template.command("use")
@click.argument("name")
@click.option("--force", "-f", is_flag=True, help="Overwrite existing Dockerfile.")
def template_use(name: str, force: bool) -> None:
    """Generate a Dockerfile from a template.

    \b
    Examples:
      dockerb template use fastapi
      dockerb template use nextjs --force
      dockerb template use go
    """
    import difflib
    from pathlib import Path

    from rich.syntax import Syntax

    from dockerbrain.templates.registry import get_template, get_template_names
    from dockerbrain.ui.cli import console as console_module

    console = console_module.get_console()
    tpl = get_template(name)

    if tpl is None:
        names = get_template_names()
        close = difflib.get_close_matches(name.lower(), names, n=3)
        hint = (
            f"Did you mean: {', '.join(close)}?" if close else f"Available: {', '.join(names)}"
        )
        raise click.ClickException(f"Unknown template '{name}'. {hint}")

    dockerfile_path = Path("Dockerfile")

    if dockerfile_path.exists() and not force:
        if not console_module.is_interactive():
            raise click.ClickException("Dockerfile already exists. Use --force to overwrite it.")
        if not click.confirm("Dockerfile already exists. Overwrite?", default=False):
            console.print("[dim]Skipped. No changes made.[/]")
            return

    # newline="\n": Dockerfiles with Windows line endings can break shell commands.
    dockerfile_path.write_text(tpl["dockerfile"], encoding="utf-8", newline="\n")
    console.print(f"[green]Created Dockerfile[/] [dim]({tpl['name']})[/]")

    dockerignore_path = Path(".dockerignore")
    if not dockerignore_path.exists():
        dockerignore_path.write_text(_DOCKERIGNORE, encoding="utf-8", newline="\n")
        console.print("[green]Created .dockerignore[/]")

    console.print()
    console.print(
        Syntax(tpl["dockerfile"], "dockerfile", theme="monokai", line_numbers=True)
    )
    console.print(
        "\n[dim]Check that file names and ports match your project, then run:[/] "
        "[cyan]docker build -t myapp .[/]"
    )
