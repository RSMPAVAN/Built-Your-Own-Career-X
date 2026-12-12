"""M2 CLI commands (spec §14.7, §16.2). The lead wires `app` into `navura_core/cli.py`:

    enc web                    start the API + website on 127.0.0.1:8787
    enc events tail [--episode] live events in the terminal
    enc gpu status             running pods and today's spend
    enc gpu stop-all           kill switch: stop every RunPod pod now
    enc clean <episode>        delete raw clips after final approval
    enc backup                 nightly backup to iCloud Drive (launchd runs it)

Secrets are never printed.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, Callable

import typer

from navura_core.envfile import PROJECT_ROOT

app = typer.Typer(help="Backend commands (M2).", no_args_is_help=True)
events_app = typer.Typer(help="Event log.", no_args_is_help=True)
gpu_app = typer.Typer(help="GPU bridge.", no_args_is_help=True)
app.add_typer(events_app, name="events")
app.add_typer(gpu_app, name="gpu")

HOST, PORT = "127.0.0.1", 8787


class JsonFormatter(logging.Formatter):
    """Structured JSON logs (§20.2)."""

    def format(self, r: logging.LogRecord) -> str:
        d = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(r.created)) + "Z", "level": r.levelname,
             "logger": r.name, "msg": r.getMessage()}
        if r.exc_info:
            d["exc"] = self.formatException(r.exc_info)[-2000:]
        return json.dumps(d, ensure_ascii=False)


LOG_CONFIG: dict[str, Any] = {
    "version": 1, "disable_existing_loggers": False,
    "formatters": {"json": {"()": JsonFormatter}},
    "handlers": {"stderr": {"class": "logging.StreamHandler", "formatter": "json", "stream": "ext://sys.stderr"}},
    "root": {"handlers": ["stderr"], "level": "INFO"},
    "loggers": {"uvicorn": {"level": "INFO"}, "uvicorn.access": {"level": "WARNING"}},
}


def _web_import_path() -> None:
    # `web/` is not an installed package (pyproject includes navura_core* and verticals* only).
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))


def _core(**kw: Any):
    _web_import_path()
    from web.api.app import Settings, build_core

    return build_core(Settings(background=False), **kw)


@app.command()
def web(reload: bool = typer.Option(False, "--reload", help="Dev only: reload on code changes.")) -> None:
    """Start the API and website on 127.0.0.1:8787 (localhost only, §14.5)."""
    import uvicorn

    _web_import_path()
    if reload:
        uvicorn.run("web.api.app:create_app", factory=True, host=HOST, port=PORT, reload=True,
                    log_config=LOG_CONFIG, app_dir=str(PROJECT_ROOT))
        return
    from web.api.app import create_app

    uvicorn.run(create_app(), host=HOST, port=PORT, log_config=LOG_CONFIG, proxy_headers=False,
                server_header=False)


def _fmt(ev: Any) -> str:
    when = ev.ts[11:19]
    colour = {"error": typer.colors.RED, "warn": typer.colors.YELLOW}.get(ev.status, None)
    line = f"{when}  {ev.episode_id or '-':<28} {ev.stage or '-':<16} {ev.type:<24} {ev.actor:<6} {ev.summary}"
    return typer.style(line, fg=colour) if colour else line


@events_app.command("tail")
def events_tail(episode: str = typer.Option(None, "--episode", help="Only this episode."),
                last: int = typer.Option(20, "--last", help="Show this many past events first."),
                follow: bool = typer.Option(True, "--follow/--no-follow"),
                poll_s: float = typer.Option(0.5, hidden=True)) -> None:
    """Live events in the terminal (reads the SQLite log directly, works without `enc web`)."""
    from navura_core.db import connect
    from navura_core.events import _row_to_event

    conn = connect()
    q = "SELECT rowid AS _r, * FROM events" + (" WHERE episode_id = ?" if episode else "")
    args: list[Any] = [episode] if episode else []
    rows = conn.execute(q + " ORDER BY rowid DESC LIMIT ?", args + [last]).fetchall()
    cursor = 0
    for r in reversed(rows):
        d = dict(r)
        cursor = d.pop("_r")
        typer.echo(_fmt(_row_to_event(d)))
    if not rows:
        cursor = conn.execute("SELECT COALESCE(MAX(rowid),0) FROM events").fetchone()[0]
    while follow:
        cond = " WHERE rowid > ?" + (" AND episode_id = ?" if episode else "")
        for r in conn.execute("SELECT rowid AS _r, * FROM events" + cond + " ORDER BY rowid",
                              [cursor] + ([episode] if episode else [])).fetchall():
            d = dict(r)
            cursor = d.pop("_r")
            typer.echo(_fmt(_row_to_event(d)))
        try:
            time.sleep(poll_s)
        except KeyboardInterrupt:
            break


def _bridge_factory() -> Any:
    core = _core()
    return core.bridge, core.ledger


# Tests replace this to inject fake providers.
BRIDGE_FACTORY: Callable[[], Any] = _bridge_factory


@gpu_app.command("status")
def gpu_status() -> None:
    """Running pods and today's spend."""
    bridge, ledger = BRIDGE_FACTORY()
    pods = bridge.pods()
    spent, cap = ledger.spend_today(), ledger.cap_usd
    typer.echo(f"Spend today ${spent:.2f} of ${cap:.2f} cap; GPU seconds today {ledger.gpu_seconds_today()}")
    if not pods:
        typer.secho("No pods running.", fg=typer.colors.GREEN)
    for p in pods:
        typer.secho(f"RUNNING {p.provider} {p.id} {p.gpu} episode={p.episode_id or '-'} "
                    f"since {p.started_at} ${p.cost_so_far_usd:.2f}", fg=typer.colors.RED)


@gpu_app.command("stop-all")
def gpu_stop_all() -> None:
    """Kill switch: stop every RunPod pod now."""
    bridge, _ = BRIDGE_FACTORY()
    stopped = bridge.stop_all()
    left = bridge.running_pods()
    typer.echo(f"Stopped {len(stopped)} pod(s)" + (": " + ", ".join(stopped) if stopped else "."))
    if left:
        typer.secho(f"{len(left)} pod(s) still running: stop them in the RunPod console now.",
                    fg=typer.colors.RED, err=True)
        raise typer.Exit(1)


@app.command()
def clean(episode: str, force: bool = typer.Option(False, "--force", help="Skip the final-approval check."),
          dry_run: bool = typer.Option(False, "--dry-run")) -> None:
    """Delete an episode's raw clips after final approval (disk guard, §16.2)."""
    from navura_core.disk import clean_episode

    try:
        res = clean_episode(PROJECT_ROOT, episode, force=force, dry_run=dry_run)
    except (PermissionError, FileNotFoundError, ValueError) as e:
        typer.secho(str(e), fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from None
    verb = "Would free" if dry_run else "Freed"
    typer.echo(f"{verb} {res.freed_bytes / 1e9:.2f} GB: " + (", ".join(res.removed) or "nothing to delete"))


@app.command()
def backup(dest: Path = typer.Option(None, "--dest", help="Default: iCloud Drive/Navura/encounter-backups")) -> None:
    """Back up the database, library/ and approved out/ (keeps 14 days)."""
    from navura_core.backup import DEFAULT_DEST, nightly_backup

    res = nightly_backup(PROJECT_ROOT, dest or DEFAULT_DEST)
    typer.echo(f"Backup in {res.folder}: {', '.join(res.copied) or 'nothing'}; pruned {len(res.pruned)} old")


if __name__ == "__main__":
    app()
