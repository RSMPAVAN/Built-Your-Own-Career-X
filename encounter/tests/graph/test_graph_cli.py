"""`enc claude next|done|worker`, `enc gate`, `enc graph run` (navura_core/cli_graph.py)."""

import json

import pytest
from typer.testing import CliRunner

from navura_core.cli_graph import app
from navura_core.contract import GateOption
from verticals.encounter.simulate import Simulator
from verticals.encounter.stub_claude import answer

runner = CliRunner()


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("ENC_ROOT", str(tmp_path))
    monkeypatch.setenv("ENC_DB_PATH", str(tmp_path / "enc.db"))
    monkeypatch.setenv("ENC_DECISIONS_PATH", str(tmp_path / "DECISIONS.md"))
    return tmp_path


def test_graph_run_and_claude_next_done(env, rt, new_ep):
    eid = new_ep(rt)
    r = runner.invoke(app, ["graph", "run", eid])
    assert r.exit_code == 0, r.output
    st = json.loads(r.stdout)
    assert st["waiting_on"] == "claude" and st["interrupt"]["kind"] == "gate_pick"  # Claude picks G1 first
    assert rt.status(eid)["stage"] == "resolve_guest"


def test_claude_cycle_via_cli(env, rt, new_ep):
    eid = new_ep(rt)
    Simulator(rt).drive(eid, until=lambda st: (st["interrupt"] or {}).get("kind") == "research")
    r = runner.invoke(app, ["claude", "next", "--claim"])
    assert r.exit_code == 0
    task = json.loads(r.stdout)
    assert task["kind"] == "research" and task["status"] == "claimed"
    out = env / "result.json"
    out.write_text(json.dumps(answer(rt.queue.get(task["id"]), env)))
    r = runner.invoke(app, ["claude", "done", task["id"], str(out)])
    assert r.exit_code == 0, r.output
    assert rt.queue.get(task["id"]).status == "done"
    assert rt.status(eid)["interrupt"]["kind"] == "review"  # graph resumed to the Fact-Checker
    r = runner.invoke(app, ["claude", "done", task["id"], str(out)])
    assert r.exit_code == 1 and "bad_state" in r.output


def test_worker_once(env, rt, new_ep):
    eid = new_ep(rt)
    rt.run(eid)
    r = runner.invoke(app, ["claude", "worker", "--slot", "1", "--once"])
    assert r.exit_code == 0 and "claimed" in r.stdout
    r = runner.invoke(app, ["claude", "worker", "--slot", "1", "--once"])
    assert "working on" in r.stdout


def test_gate_cli_refuses_without_claude_json(env, rt):
    rt.gates.write_options("e1", "g3_script", [GateOption(option_id="A", summary="a"),
                                              GateOption(option_id="B", summary="b")])
    rt.gates.write_claude_pick("e1", "g3_script", "A", "r")
    rt.gates.open("e1", "g3_script")
    (env / "episodes" / "e1" / "gates" / "g3_script.claude.json").unlink()
    r = runner.invoke(app, ["gate", "e1", "g3_script"])
    assert r.exit_code == 2 and "Refusing" in r.output


def test_gate_cli_agree_and_debate(env, rt, new_ep):
    eid = new_ep(rt)
    sim = Simulator(rt)
    sim.drive(eid, until=lambda st: (st["interrupt"] or {}).get("gate_id") == "g1_brief")
    r = runner.invoke(app, ["gate", eid, "g1_brief"], input="A\n")
    assert r.exit_code == 0, r.output
    assert "Claude picked A" in r.output and "Agreed" in r.output
    assert rt.gates.get(eid, "g1_brief").final == "A"
    sim.drive(eid, until=lambda st: (st["interrupt"] or {}).get("gate_id") == "g3_script")
    r = runner.invoke(app, ["gate", eid, "g3_script"], input="B\nB is punchier\n")
    assert r.exit_code == 0 and "Claude replies via task" in r.output
    reply = rt.queue.list(status="pending", episode_id=eid)[0]
    rt.complete_claude_task(reply.id, {"text": "A is sourced"})
    r = runner.invoke(app, ["gate", eid, "g3_script"], input="\nB\n\n")
    assert r.exit_code == 0, r.output
    assert "A is sourced" in r.output and "Decided: B" in r.output
    r = runner.invoke(app, ["gate", eid, "g3_script"])
    assert "already decided" in r.output
