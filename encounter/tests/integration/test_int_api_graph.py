"""End to end through the HTTP API: the website's calls drive M3's LangGraph episode thread,
the scheduler runs the graph, and every event reaches /api/events and the SSE stream."""

from __future__ import annotations

from fastapi.testclient import TestClient

from navura_core.contract import GATES, STAGES
from verticals.encounter.graph import CHAIN

from .conftest import BASE, ORIGIN, Owner, create_episode, sse_events, wait_for

GATE_ORDER = [i.split(":", 1)[1] for i in CHAIN if i.startswith("gate:")]


def _types(events: list[dict], t: str, **match) -> list[int]:
    return [i for i, e in enumerate(events) if e["type"] == t
            and all(e.get(k) == v or e["payload"].get(k) == v for k, v in match.items())]


def test_stub_episode_through_every_gate(client, root):
    core = client.app.state.core
    assert core.graph_rt.log is core.log and core.graph_rt.conn is core.conn  # one EventLog per process
    marker = core.log.emit("stage.progress", actor="system", summary="test marker")

    eid = create_episode(client, "Swami Vivekananda")
    owner = Owner(client, root)
    owner.drive(eid)

    ep = client.get(f"/api/episodes/{eid}").json()
    assert ep["state"] == "done" and ep["stage"] == "release"
    assert all(s["state"] == "done" for s in ep["stages"])
    assert sorted(owner.seen_blind) == sorted(GATES)  # every gate was shown blind first
    assert "why:g3_script" in owner.log and "claude:gate_reply:g3_script" in owner.log
    assert "manual:studio_adapter" in owner.log

    # SSE carries exactly what /api/events has, in emit order
    streamed = [e for e in sse_events(client, last_event_id=marker.id) if e["episode_id"] == eid]
    listed = client.get("/api/events", params={"episode_id": eid, "limit": 1000}).json()[::-1]
    assert [e["id"] for e in streamed] == [e["id"] for e in listed]
    ev = streamed
    assert [e["type"] for e in ev].count("episode.created") == 1 and ev[0]["type"] == "episode.created"
    assert ev[1]["type"] == "stage.started" and ev[1]["stage"] == "intake"

    # stages start in graph order
    first_start = [next(i for i, e in enumerate(ev) if e["type"] == "stage.started" and e["stage"] == s)
                   for s in STAGES + ["release"]]
    assert first_start == sorted(first_start)

    # each gate: Claude's pick task done -> opened -> user picked -> revealed -> decided, gates in order
    last = -1
    for gid in GATE_ORDER:
        opened, = _types(ev, "gate.opened", gate_id=gid)
        picked, = _types(ev, "gate.user_picked", gate_id=gid)
        revealed, = _types(ev, "gate.claude_revealed", gate_id=gid)
        decided, = _types(ev, "gate.decided", gate_id=gid)
        assert last < opened < picked < revealed < decided, gid
        last = decided
    g3 = [e["type"] for e in ev if e["stage"] == "g3_script" and e["type"].startswith("gate.")]
    assert g3 == ["gate.opened", "gate.user_picked", "gate.claude_revealed", "gate.why", "gate.reply", "gate.decided"]
    assert ev[-1]["type"] == "graph.resumed" or ev[-1]["stage"] in ("release", "council_release")
    assert any(e["type"] == "graph.interrupted" for e in ev)

    # §9 records: one DECISIONS line per gate, in the tmp root only (the fixture guards the real file)
    lines = (root / "DECISIONS.md").read_text().splitlines()
    assert len(lines) == len(GATES) and all(eid in ln for ln in lines)
    assert "G3 user=B claude=A final=B agreed=false" in next(ln for ln in lines if " G3 " in ln)

    # the Sheets mirror (an EventLog subscriber) got the graph's events too
    mirrored = {r["cells"][9] for r in core.sheets.pending()}
    assert {e["id"] for e in ev} <= mirrored

    # the graph ran as scheduler jobs in the mac_light pool
    jobs = [j for j in core.queue.list(pool="mac_light") if j.kind == "graph_advance" and j.episode_id == eid]
    assert jobs and all(j.status == "done" for j in jobs)


def test_two_episodes_side_by_side(client, root):
    a = create_episode(client, "Rabindranath Tagore")
    b = create_episode(client, "APJ Abdul Kalam")
    owner = Owner(client, root)

    def g1_open(eid: str) -> bool:
        return any(g["episode_id"] == eid and g["gate_id"] == "g1_brief"
                   for g in client.get("/api/gates", params={"status": "open"}).json())

    for eid in (a, b):
        owner.drive(eid, until=lambda eid=eid: g1_open(eid))
    inbox = client.get("/api/gates", params={"status": "open"}).json()
    assert {(g["episode_id"], g["gate_id"]) for g in inbox} == {(a, "g1_brief"), (b, "g1_brief")}
    assert all(g["claude_pick"] is None for g in inbox), inbox
    for eid in (a, b):
        ep = client.get(f"/api/episodes/{eid}").json()
        assert ep["stage"] == "g1_brief" and ep["state"] == "waiting_owner" and ep["waiting_on"] == "owner"

    # interleave both to the end
    live = {a, b}
    while live:
        for eid in sorted(live):
            if not owner.step(eid):
                live.discard(eid)
    for eid in (a, b):
        assert client.get(f"/api/episodes/{eid}").json()["state"] == "done"
        evs = client.get("/api/events", params={"episode_id": eid, "limit": 1000}).json()
        assert {e["episode_id"] for e in evs} == {eid}
        assert sum(e["type"] == "gate.decided" for e in evs) == len(GATES)


def test_restart_resumes_through_the_api(make_app, root):
    # 1) the process dies with a graph advance still queued: the next process runs it
    with TestClient(make_app(background=False), base_url=BASE) as c:
        eid = create_episode(c, "Sarojini Naidu")
        assert c.get(f"/api/episodes/{eid}").json()["state"] == "todo"
    with TestClient(make_app(), base_url=BASE) as c:
        owner = Owner(c, root)

        def g3_open() -> bool:
            return any(g["episode_id"] == eid and g["gate_id"] == "g3_script"
                       for g in c.get("/api/gates", params={"status": "open"}).json())
        owner.drive(eid, until=g3_open)

    # 2) a new app instance on the same database picks up at the open gate; nothing earlier re-runs
    with TestClient(make_app(), base_url=BASE) as c:
        ep = c.get(f"/api/episodes/{eid}").json()
        assert ep["stage"] == "g3_script" and ep["state"] == "waiting_owner"
        gate = c.get(f"/api/episodes/{eid}/gates/g3_script").json()
        assert gate["status"] == "open" and gate["claude_pick"] is None
        Owner(c, root).drive(eid)
        assert c.get(f"/api/episodes/{eid}").json()["state"] == "done"
        evs = c.get("/api/events", params={"episode_id": eid, "limit": 1000}).json()
        starts = [e["stage"] for e in evs if e["type"] == "stage.started"]
        assert starts.count("intake") == 1 and starts.count("script") == 1
        assert sum(e["type"] == "episode.created" for e in evs) == 1


def test_run_button_and_blind_inbox(client, root):
    eid = create_episode(client, "Kalpana Chawla")
    wait_for(lambda: client.get("/api/claude-tasks", params={"status": "pending"}).json(), what="first Claude task")
    r = client.post(f"/api/episodes/{eid}/run", headers=ORIGIN)  # Run while waiting: harmless
    assert r.status_code == 200
    ep = wait_for(lambda: (e := client.get(f"/api/episodes/{eid}").json())["state"] == "waiting_claude" and e,
                  what="waiting_claude")
    assert ep["waiting_on"] == "claude"
    tasks = client.get("/api/claude-tasks", params={"status": "pending"}).json()
    assert len([t for t in tasks if t["episode_id"] == eid]) == 1  # the Run click made no duplicate task


def test_health_claude_slot_shows_the_task_queue(client, root):
    create_episode(client, "C V Raman")
    wait_for(lambda: client.get("/api/claude-tasks", params={"status": "pending"}).json(), what="a Claude task")
    h = client.get("/api/health").json()
    assert h["slots"]["claude"]["queue"] == 1 and h["slots"]["claude"]["used"] == 0
