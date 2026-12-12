"""M3 dry run (§12 M3, §19.5, §23.5): every agent node, reviewer and gate fires once."""

from collections import Counter

from navura_core.contract import GATES, STAGES, GateDecide, GatePick
from verticals.encounter.company import COUNCIL_GATES, REVIEW_TABLE
from verticals.encounter.simulate import Simulator


def chrono(rt, eid=None):
    return list(reversed(rt.log.list(episode_id=eid, limit=10000)))


def test_dry_run_every_agent_reviewer_and_gate_once(rt, new_ep, tmp_path):
    eid = new_ep(rt)
    st = Simulator(rt).drive(eid)
    assert st["done"] and st["errors"] == []
    ev = chrono(rt, eid)
    started = [e.stage for e in ev if e.type == "stage.started"]
    assert started == STAGES + ["release"]  # each §8 stage once, in graph order
    assert Counter(e.type for e in ev)["stage.completed"] == len(started)
    assert not [e for e in ev if e.type == "stage.failed"]

    # every reviewer of every §19.2 row: requested once, passed once, requested before passed
    for rule in REVIEW_TABLE.values():
        for r in rule.reviewers:
            req = [i for i, e in enumerate(ev) if e.type == "review.requested"
                   and e.payload["work"] == rule.work and e.payload["reviewer"] == r]
            ok = [i for i, e in enumerate(ev) if e.type == "review.passed"
                  and e.payload["work"] == rule.work and e.payload["reviewer"] == r]
            assert len(req) == 1 and len(ok) == 1 and req[0] < ok[0], (rule.work, r)

    # every gate opened and decided once, in graph order; Claude's pick existed before the owner was asked
    opened = [e.payload["gate_id"] for e in ev if e.type == "gate.opened"]
    assert opened == list(GATES)
    assert [e.payload["gate_id"] for e in ev if e.type == "gate.decided"] == list(GATES)
    tasks = rt.queue.list(episode_id=eid)
    kinds = Counter(t.kind for t in tasks)
    assert kinds["council"] == 3 and {t.stage for t in tasks if t.kind == "council"} == set(COUNCIL_GATES)
    assert kinds["gate_pick"] == len(GATES) - 3
    assert kinds["review"] == len(REVIEW_TABLE)
    for k in ("research", "slices", "script", "script_qa", "shot_plan"):
        assert kinds[k] == 1
    for g in GATES:
        i_open = next(i for i, e in enumerate(ev) if e.type == "gate.opened" and e.payload["gate_id"] == g)
        i_pick = max(i for i, e in enumerate(ev) if e.type == "claude.task_completed" and e.stage == g)
        assert i_pick < i_open, g
        assert (tmp_path / "episodes" / eid / "gates" / f"{g}.claude.json").exists()
        assert (tmp_path / "episodes" / eid / "gates" / f"{g}.decision.json").exists()

    # every Claude task was created, claimed and completed; manual task requested and uploaded
    c = Counter(e.type for e in ev)
    assert c["claude.task_created"] == c["claude.task_claimed"] == c["claude.task_completed"] == len(tasks)
    assert c["manual.requested"] == 1 and c["manual.uploaded"] == 1
    assert c["graph.interrupted"] == c["graph.resumed"] > 0
    assert c["episode.created"] == 1 and ev[0].type == "episode.created"

    # artifacts on disk, one DECISIONS line per gate
    d = tmp_path / "episodes" / eid
    for f in ["brief.json", "guest_plan.json", "factsheet.json", "slices.json", "script.json", "script_qa.json",
              "audio/timings.json", "continuity.json", "shots.json", "frames/manifest.json", "clips/manifest.json",
              "out/rough_cut.json", "out/package.json", "out/post_copy.md", "release.json"]:
        assert (d / f).exists(), f
    assert len((tmp_path / "DECISIONS.md").read_text().splitlines()) == len(GATES)


def test_two_episodes_side_by_side(rt, new_ep):
    a, b = new_ep(rt, "20261212-alpha"), new_ep(rt, "20261213-beta", name="Beta Guest")
    sim = Simulator(rt)
    at_gate = lambda st: st["waiting_on"] == "owner" and "gate_id" in (st["interrupt"] or {})
    sim.drive(a, until=at_gate)
    sim.drive(b, until=at_gate)
    inbox = rt.gates.list("open")
    assert {(g.episode_id, g.gate_id) for g in inbox} == {(a, "g1_brief"), (b, "g1_brief")}
    assert all(g.claude_pick is None for g in inbox)  # still blind in the inbox
    # interleave to the end
    live = {a, b}
    while live:
        for e in list(live):
            if not sim.step(e):
                live.discard(e)
    for e in (a, b):
        evs = rt.log.list(episode_id=e, limit=10000)
        assert all(x.episode_id == e for x in evs)
        assert [x.stage for x in reversed(evs) if x.type == "stage.started"] == STAGES + ["release"]
        assert rt.status(e)["done"]
    assert rt.gates.list("open") == []
    # isolation: each episode wrote only its own folder
    assert rt.abs(f"episodes/{a}/script.json").read_text() != rt.abs(f"episodes/{b}/script.json").read_text()


def test_disagreement_inside_graph(rt, new_ep):
    eid = new_ep(rt)

    def owner(g):
        if g.gate_id == "g3_script":
            return GatePick(option_id="B"), None
        return (GatePick(quick_accept=True) if g.quick_accept_allowed else GatePick(option_id="A")), None
    sim = Simulator(rt, owner=owner)
    sim.drive(eid, until=lambda st: (st["interrupt"] or {}).get("gate_id") == "g3_script")
    sim.step(eid)  # blind pick B vs Council's A -> debating, then decide B
    g = rt.gates.get(eid, "g3_script")
    assert g.final == "B" and g.agreed is False and g.claude_pick == "A"
    assert rt.snapshot(eid).values["gate_decisions"]["g3_script"] == "B"
