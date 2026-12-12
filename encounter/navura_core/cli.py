"""`enc` command line (spec §9, §14.7).

Commands come from each area's own typer app:
- `doctor` (here)
- `web`, `events tail`, `gpu status|stop-all`, `clean`, `backup` (navura_core.cli_web, M2)
- `claude next|done|worker`, `graph run`, `gate` (navura_core.cli_graph, M3)
- `media …` (navura_core.media.cli, M4–M7)
"""

from __future__ import annotations

import typer

from navura_core.cli_graph import app as graph_cli
from navura_core.cli_web import app as web_cli
from navura_core.doctor import GREEN, RED, run_checks
from navura_core.media.cli import app as media_app

app = typer.Typer(help="The Encounter pipeline (Navura Media).", no_args_is_help=True)
app.add_typer(web_cli)  # merged at top level: web, events, gpu, clean, backup
app.add_typer(graph_cli)  # merged at top level: claude, graph, gate
app.add_typer(media_app, name="media", help="Media helpers: watermark, conform, proxy, loudness, assemble, QA.")

COLOURS = {"green": typer.colors.GREEN, "amber": typer.colors.YELLOW, "red": typer.colors.RED}


@app.command()
def doctor(
    milestone: int = typer.Option(1, "--milestone", "-m", help="Target milestone: checks needed by it must be green."),
    offline: bool = typer.Option(False, "--offline", help="Skip checks that call ElevenLabs, RunPod or Sheets."),
) -> None:
    """Setup and health check (Part A9). Online, it sends one test row to the Sheets log."""
    results = run_checks(milestone, offline, sheets_test_row=not offline)
    width = max(len(r.name) for r in results)
    for r in results:
        mark = {"green": "OK  ", "amber": "LATER", "red": "FAIL"}[r.status]
        typer.secho(f"{mark:5} {r.name:<{width}}  M{r.needed_by}  {r.detail}", fg=COLOURS[r.status])
    reds = sum(r.status == RED for r in results)
    greens = sum(r.status == GREEN for r in results)
    typer.echo(f"\n{greens} green, {reds} red, {len(results) - greens - reds} amber (target M{milestone}).")
    raise typer.Exit(1 if reds else 0)


if __name__ == "__main__":
    app()
