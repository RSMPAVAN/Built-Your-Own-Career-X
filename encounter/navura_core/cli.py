"""`enc` command line (spec §9, §14.7)."""

from __future__ import annotations

import typer

from navura_core import auth as auth_lib
from navura_core.doctor import GREEN, RED, run_checks
from navura_core.envfile import ENV_PATH, set_env_value

app = typer.Typer(help="The Encounter pipeline (Navura Media).", no_args_is_help=True)
auth_app = typer.Typer(help="Login secrets in .env.", no_args_is_help=True)
claude_app = typer.Typer(help="Claude task queue (M3).", no_args_is_help=True)
events_app = typer.Typer(help="Event log (M2).", no_args_is_help=True)
graph_app = typer.Typer(help="LangGraph episodes (M3).", no_args_is_help=True)
gpu_app = typer.Typer(help="GPU bridge (M2).", no_args_is_help=True)
for name, sub in [("auth", auth_app), ("claude", claude_app), ("events", events_app), ("graph", graph_app), ("gpu", gpu_app)]:
    app.add_typer(sub, name=name)

COLOURS = {"green": typer.colors.GREEN, "amber": typer.colors.YELLOW, "red": typer.colors.RED}


def _not_built(milestone: str) -> None:
    typer.secho(f"Not built yet: arrives in {milestone}.", fg=typer.colors.YELLOW, err=True)
    raise typer.Exit(2)


@app.command()
def doctor(
    milestone: int = typer.Option(1, "--milestone", "-m", help="Target milestone: checks needed by it must be green."),
    offline: bool = typer.Option(False, "--offline", help="Skip checks that call ElevenLabs or RunPod."),
) -> None:
    """Setup and health check (Part A9)."""
    results = run_checks(milestone, offline)
    width = max(len(r.name) for r in results)
    for r in results:
        mark = {"green": "OK  ", "amber": "LATER", "red": "FAIL"}[r.status]
        typer.secho(f"{mark:5} {r.name:<{width}}  M{r.needed_by}  {r.detail}", fg=COLOURS[r.status])
    reds = sum(r.status == RED for r in results)
    greens = sum(r.status == GREEN for r in results)
    typer.echo(f"\n{greens} green, {reds} red, {len(results) - greens - reds} amber (target M{milestone}).")
    raise typer.Exit(1 if reds else 0)


@auth_app.command("set-password")
def set_password(
    password: str = typer.Option(..., prompt=True, hide_input=True, confirmation_prompt=True),
) -> None:
    """Write the bcrypt hash of the website password to .env."""
    set_env_value("ENC_PASSWORD_HASH", auth_lib.hash_password(password))
    typer.echo(f"ENC_PASSWORD_HASH written to {ENV_PATH}.")


@auth_app.command("new-secret")
def new_secret() -> None:
    """Create (or rotate) ENC_SESSION_SECRET in .env."""
    set_env_value("ENC_SESSION_SECRET", auth_lib.new_session_secret())
    typer.echo(f"ENC_SESSION_SECRET written to {ENV_PATH}. Existing sessions are now invalid.")


@app.command()
def web() -> None:
    """Start the API and website on 127.0.0.1:8787."""
    _not_built("M2")


@app.command()
def gate(episode_id: str, stage: str) -> None:
    """Run the two-pick gate for a stage (spec §9)."""
    _not_built("M3")


@claude_app.command("next")
def claude_next() -> None:
    """Print the oldest pending Claude task."""
    _not_built("M3")


@claude_app.command("done")
def claude_done(task_id: str, result_json: str) -> None:
    """Complete a Claude task with its result file."""
    _not_built("M3")


@events_app.command("tail")
def events_tail(episode: str = typer.Option(None, "--episode")) -> None:
    """Live events in the terminal."""
    _not_built("M2")


@graph_app.command("run")
def graph_run(episode_id: str) -> None:
    """Advance an episode's graph to the next interrupt."""
    _not_built("M3")


@gpu_app.command("status")
def gpu_status() -> None:
    """Running pods and today's spend."""
    _not_built("M2")


@gpu_app.command("stop-all")
def gpu_stop_all() -> None:
    """Kill switch: stop every RunPod pod now."""
    _not_built("M2")


if __name__ == "__main__":
    app()
