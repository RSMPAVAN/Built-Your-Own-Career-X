"""CLI for the graph, the Claude task queue and gates (spec §9, §14.7, §23.2).
The lead wires `app` into `enc` (navura_core/cli.py):

    enc claude next [--claim]           oldest pending Claude task (JSON + instructions)
    enc claude done <task_id> <result.json>
    enc claude worker --slot N [--once]  claim tasks one after another for one Claude Code terminal
    enc gate <episode_id> <gate_id>      the §9 two-pick gate in the terminal
    enc graph run <episode_id>           the Run button

Paths come from ENC_DB_PATH / ENC_ROOT / ENC_DECISIONS_PATH (defaults: data/encounter.db,
the project root, DECISIONS.md).
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import typer

from navura_core.claude_queue import TaskError
from navura_core.contract import ClaudeTask, GateDecide, GatePick
from navura_core.envfile import PROJECT_ROOT
from navura_core.gates import REDO, GateError

app = typer.Typer(help="Graph, Claude task queue and gates (M3).", no_args_is_help=True)
claude_app = typer.Typer(help="Claude task queue.", no_args_is_help=True)
graph_app = typer.Typer(help="LangGraph episodes.", no_args_is_help=True)
app.add_typer(claude_app, name="claude")
app.add_typer(graph_app, name="graph")
manual_app = typer.Typer(help="Manual tasks (owner jobs).", no_args_is_help=True)
app.add_typer(manual_app, name="manual")


def runtime(vertical: str = "encounter"):
    from navura_core.graph_runtime import GraphRuntime
    root = Path(os.environ.get("ENC_ROOT", PROJECT_ROOT))
    return GraphRuntime(vertical, db_path=os.environ.get("ENC_DB_PATH") or None, root=root,
                        decisions_path=os.environ.get("ENC_DECISIONS_PATH") or PROJECT_ROOT / "DECISIONS.md")


def _fail(msg: str, code: int = 1) -> None:
    typer.secho(msg, fg=typer.colors.RED, err=True)
    raise typer.Exit(code)


def _print_task(t: ClaudeTask) -> None:
    typer.echo(json.dumps(t.model_dump(), indent=2))
    typer.echo(f"\nWhen finished: enc claude done {t.id} <result.json>", err=True)


# ---- claude --------------------------------------------------------------------

@claude_app.command("next")
def claude_next(claim: bool = typer.Option(False, "--claim", help="Also claim it.")) -> None:
    """Print the oldest pending Claude task."""
    rt = runtime()
    t = rt.queue.next_pending()
    if t is None:
        typer.echo("No pending Claude tasks.")
        return
    if claim:
        t = rt.queue.claim(t.id)
    _print_task(t)


@claude_app.command("done")
def claude_done(task_id: str, result: Path = typer.Argument(..., exists=True, dir_okay=False)) -> None:
    """Write a task's result and resume its episode's graph."""
    try:
        output = json.loads(result.read_text())
    except json.JSONDecodeError as e:
        _fail(f"{result} is not valid JSON: {e}")
    rt = runtime()
    try:
        t = rt.complete_claude_task(task_id, output)
    except (TaskError, GateError) as e:
        _fail(f"{e.code}: {e}")
    st = rt.status(t.episode_id)
    typer.echo(f"Task {t.id} done. Episode {t.episode_id} now at {st['stage']}"
               + (f", waiting on {st['waiting_on']}" if st["waiting_on"] else ""))


@claude_app.command("worker")
def claude_worker(slot: int = typer.Option(..., "--slot", min=1, help="Worker slot (SLOTS_CLAUDE, §23.1)."),
                  once: bool = typer.Option(False, "--once", help="One step, then exit."),
                  poll: float = typer.Option(5.0, "--poll", help="Seconds between checks.")) -> None:
    """Take Claude tasks one after another from any episode (max 1 claimed task per episode)."""
    rt = runtime()
    while True:
        mine = rt.queue.claimed_by_slot(slot)
        if mine:
            typer.echo(f"slot {slot}: working on {mine.id} ({mine.kind}, {mine.episode_id}); "
                       f"finish with: enc claude done {mine.id} <result.json>")
        else:
            try:
                t = rt.queue.claim(slot=slot)
            except TaskError:
                t = None  # another worker took it first
            if t:
                typer.echo(f"slot {slot}: claimed")
                _print_task(t)
            else:
                typer.echo(f"slot {slot}: no pending tasks")
        if once:
            return
        time.sleep(poll)


# ---- graph ---------------------------------------------------------------------

@graph_app.command("run")
def graph_run(episode_id: str) -> None:
    """Advance an episode's graph until its next pause (same as the Run button)."""
    rt = runtime()
    try:
        st = rt.run(episode_id)
    except FileNotFoundError as e:
        _fail(str(e))
    typer.echo(json.dumps(st, indent=2, default=str))


# ---- gate (§9 in the terminal) ---------------------------------------------------

@app.command("gate")
def gate(episode_id: str, gate_id: str) -> None:
    """Run the two-pick gate for one episode in the terminal (§9)."""
    rt = runtime()
    try:
        g = rt.gates.get(episode_id, gate_id)
    except GateError as e:
        _fail(f"{e.code}: {e}")
    if g.status == "decided":
        typer.echo(f"{g.name} already decided: {g.final}")
        return
    attempt = rt.gates.attempt(episode_id, gate_id)
    if rt.gates.claude_pick(episode_id, gate_id, attempt=attempt) is None:
        _fail(f"Refusing: {gate_id}.claude.json is missing. Claude writes its pick before you are asked (§9).", 2)
    typer.echo(f"{g.name} ({episode_id})")
    for o in g.options:
        typer.echo(f"  [{o.option_id}] {o.summary}" + (f"  ({', '.join(o.artifact_paths)})" if o.artifact_paths else ""))
    ids = [o.option_id for o in g.options]
    try:
        if g.status == "open":
            hint = "/".join(ids) + (", or q = accept Claude's pick" if g.quick_accept_allowed else "")
            choice = typer.prompt(f"Your pick, blind ({hint})").strip()
            body = GatePick(quick_accept=True) if choice.lower() == "q" else GatePick(option_id=choice)
            g = rt.pick_gate(episode_id, gate_id, body)
            typer.echo(f"Claude picked {g.claude_pick}: {g.claude_reason}")
        if g.agreed:
            g = rt.decide_gate(episode_id, gate_id, GateDecide(final=g.user_pick))
            typer.echo(f"Agreed. Decided: {g.final}")
            return
        for r in g.rounds:
            typer.echo(f"  {r.who}: {r.text}")
        user_rounds = sum(r.who == "user" for r in g.rounds)
        if g.rounds and g.rounds[-1].who == "user":
            typer.echo("Waiting for Claude's reply to your reason (Claude task "
                       f"{rt.gates.reply_task_id(episode_id, gate_id)}).")
        elif user_rounds < 2:
            why = typer.prompt("Why your pick? (Enter to decide now)", default="", show_default=False).strip()
            if why:
                g = rt.why_gate(episode_id, gate_id, why)
                typer.echo(f"Saved. Claude replies via task {rt.gates.reply_task_id(episode_id, gate_id)}; "
                           f"run `enc gate {episode_id} {gate_id}` again after it answers.")
                return
        final = typer.prompt(f"Final ({'/'.join(ids)}/{REDO}); your pick wins a tie", default=g.user_pick).strip()
        note = typer.prompt("Note for the stage", default="", show_default=False).strip() or None
        g = rt.decide_gate(episode_id, gate_id, GateDecide(final=final, note=note))
        typer.echo(f"Decided: {g.final}")
    except GateError as e:
        _fail(f"{e.code}: {e}")


@manual_app.command("list")
def manual_list(status: str = typer.Option(None, help="requested | uploaded | approved | cancelled")) -> None:
    rt = runtime()
    for t in rt.manual.list(status=status):
        typer.echo(f"{t.id}  {t.status:<9}  {t.title}")


@manual_app.command("cancel")
def manual_cancel(task_id: str = typer.Argument(None), reason: str = typer.Option(..., "--reason"),
                  key_prefix: str = typer.Option(None, "--key-prefix", help="Cancel every open task whose key starts with this.")) -> None:
    from navura_core.manual_tasks import ManualTaskError
    rt = runtime()
    if key_prefix:
        ids = rt.manual.open_ids_with_key_prefix(key_prefix)
    elif task_id:
        ids = [task_id]
    else:
        _fail("give a task id or --key-prefix")
    for tid in ids:
        try:
            t = rt.manual.cancel(tid, reason)
            typer.echo(f"cancelled {t.id}  {t.title}")
        except ManualTaskError as e:
            _fail(f"{tid}: {e}")
    if not ids:
        typer.echo("nothing to cancel")
