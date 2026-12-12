"""Conditional edges: QA retries, gate redo, review loop, invalid Claude output, why rounds, restart."""

import os
import subprocess
import sys
import textwrap
from pathlib import Path

from navura_core.contract import STAGES, GateDecide, GatePick
from verticals.encounter.simulate import Simulator

ROOT = Path(__file__).resolve().parents[2]


def started(rt, eid, stage):
    return sum(1 for e in rt.log.list(episode_id=eid, type="stage.started", limit=10000) if e.stage == stage)


def test_qa_failure_regenerates_only_that_shot(make_rt, new_ep):
    rt = make_rt(qa_failures={"sh2": 2})
    eid = new_ep(rt)
    st = Simulator(rt).drive(eid)
    assert st["done"] and st["errors"] == []
    assert started(rt, eid, "shot_gen") == 3 and started(rt, eid, "qa") == 3
    failed = rt.log.list(episode_id=eid, type="qa.failed")
    assert [e.payload["shot_id"] for e in failed] == ["sh2", "sh2"]
    progress = [e.payload["shots"] for e in reversed(rt.log.list(episode_id=eid, type="stage.progress"))
                if e.stage == "shot_gen"]
    assert progress[1:] == [["sh2"], ["sh2"]]  # retries regenerate that shot only


def test_qa_gives_up_after_three_retries(make_rt, new_ep):
    rt = make_rt(qa_failures={"sh1": 9})
    eid = new_ep(rt)
    st = Simulator(rt).drive(eid)
    assert st["done"]
    assert started(rt, eid, "shot_gen") == 4  # first try + 3 retries
    assert any("sh1 failed after 3 retries" in e for e in st["errors"])


def test_gate_redo_goes_back_with_note(rt, new_ep):
    eid = new_ep(rt)
    redone = []

    def owner(g):
        if g.gate_id == "g2_slices" and not redone:
            redone.append(1)
            return GatePick(quick_accept=True), GateDecide(final="redo", note="more conflict please")
        return (GatePick(quick_accept=True) if g.quick_accept_allowed else GatePick(option_id="A")), None
    st = Simulator(rt, owner=owner).drive(eid)
    assert st["done"]
    assert started(rt, eid, "slices") == 2 and started(rt, eid, "research") == 1
    slice_tasks = [t for t in rt.queue.list(episode_id=eid) if t.kind == "slices"]
    assert len(slice_tasks) == 2 and slice_tasks[1].input["note_from_user"] == "more conflict please"
    assert len([t for t in rt.queue.list(episode_id=eid) if t.kind == "gate_pick" and t.stage == "g2_slices"]) == 2
    lines = rt.gates.decisions_path.read_text().splitlines()
    assert sum(" G2 " in ln for ln in lines) == 2 and "final=redo" in lines[1]


def test_review_changes_requested_sends_work_back(rt, new_ep):
    eid = new_ep(rt)
    calls = []

    def review(task):
        if task.input["work"] == "slices" and not calls:
            calls.append(1)
            return {"verdicts": [{"reviewer": "showrunner", "passed": False, "findings": ["slice 3 is dull"]},
                                 {"reviewer": "trend-scout", "passed": True, "findings": []}]}
        return None
    st = Simulator(rt, answers={"review": review}).drive(eid)
    assert st["done"]
    assert started(rt, eid, "slices") == 2
    ch = rt.log.list(episode_id=eid, type="review.changes_requested")
    assert len(ch) == 1 and ch[0].payload["reviewer"] == "showrunner"
    second = [t for t in rt.queue.list(episode_id=eid) if t.kind == "slices"][1]
    assert "slice 3 is dull" in second.input["note_from_user"]


def test_invalid_claude_output_is_changes_requested_and_asked_again(rt, new_ep):
    eid = new_ep(rt)
    bad = []

    def research(task):
        if not bad:
            bad.append(1)
            return {"guest_name": "x", "facts": [{"id": "f1", "claim": "c", "source_url": "no-url"}]}
        return None
    st = Simulator(rt, answers={"research": research}).drive(eid)
    assert st["done"]
    ch = rt.log.list(episode_id=eid, type="review.changes_requested")
    assert len(ch) == 1 and ch[0].payload["reviewer"] == "schema"
    tasks = [t for t in rt.queue.list(episode_id=eid) if t.kind == "research"]
    assert [t.status for t in tasks] == ["failed", "done"] and tasks[1].input["previous_errors"]
    assert not rt.log.list(episode_id=eid, type="stage.failed")


def test_why_round_while_graph_waits(rt, new_ep):
    eid = new_ep(rt)
    sim = Simulator(rt)
    sim.drive(eid, until=lambda st: (st["interrupt"] or {}).get("gate_id") == "g4_guest_image")
    rt.pick_gate(eid, "g4_guest_image", GatePick(option_id="B"))
    rt.why_gate(eid, "g4_guest_image", "B looks more like the 1893 photos")
    assert rt.pending(eid)["gate_id"] == "g4_guest_image"  # still waiting on the owner
    t = rt.queue.list(status="pending", episode_id=eid)[0]
    assert t.kind == "gate_reply"
    rt.complete_claude_task(t.id, {"text": "A matches the frontal reference better"})
    g = rt.gates.get(eid, "g4_guest_image")
    assert [r.who for r in g.rounds] == ["user", "claude"] and rt.pending(eid)["gate_id"] == "g4_guest_image"
    rt.decide_gate(eid, "g4_guest_image", GateDecide(final="B"))
    assert rt.status(eid)["stage"] != "g4_guest_image" or rt.pending(eid).get("gate_id") != "g4_guest_image"
    assert sim.drive(eid)["done"]


def test_crash_and_restart_resume_at_exact_node(tmp_path, new_ep, make_rt):
    rt = make_rt()
    eid = new_ep(rt)
    rt.close()
    script = textwrap.dedent(f"""
        import os
        from pathlib import Path
        from verticals.encounter import graph
        def crash(self, state):
            with self.step(state, "frames"):
                os._exit(3)
        graph.Nodes.frames = crash
        from navura_core.graph_runtime import GraphRuntime
        from verticals.encounter.simulate import Simulator
        root = Path({str(tmp_path)!r})
        rt = GraphRuntime(db_path=root / "enc.db", root=root, decisions_path=root / "DECISIONS.md")
        Simulator(rt).drive({eid!r})
    """)
    p = subprocess.run([sys.executable, "-c", script], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)},
                       capture_output=True, text=True, timeout=120)
    assert p.returncode == 3, p.stderr[-2000:]

    rt2 = make_rt()  # new runtime over the same checkpoint DB
    st = rt2.status(eid)
    assert st["next"] == ["frames"] and st["interrupt"] is None
    before = {s: started(rt2, eid, s) for s in STAGES}
    assert before["frames"] == 1 and before["shot_gen"] == 0
    st = Simulator(rt2).drive(eid)
    assert st["done"]
    after = {s: started(rt2, eid, s) for s in STAGES}
    for s in STAGES[:STAGES.index("frames")]:
        assert after[s] == before[s] == 1, s  # nothing before the crash ran again
    assert after["frames"] == 2 and after["shot_gen"] == 1
    assert any("after a restart" in e.summary for e in rt2.log.list(episode_id=eid, type="graph.resumed"))


def test_restart_while_waiting_on_claude(tmp_path, new_ep, make_rt):
    rt = make_rt()
    eid = new_ep(rt)
    rt.run(eid)
    sim = Simulator(rt)
    sim.drive(eid, until=lambda st: (st["interrupt"] or {}).get("kind") == "research")
    task_id = rt.pending(eid)["task_id"]
    rt.close()
    rt2 = make_rt()
    assert rt2.pending(eid)["task_id"] == task_id
    assert rt2.run(eid)["waiting_on"] == "claude"  # Run while waiting is a no-op
    Simulator(rt2).step(eid)
    assert started(rt2, eid, "research") == 1 and started(rt2, eid, "intake") == 1
