"""Every endpoint in the contract, with TestClient (no network)."""

from __future__ import annotations

import json

from navura_core.contract import ApiError, Episode, Gate, Health, ManualTask

from .conftest import ORIGIN, brief, new_episode, open_gate


def err(r) -> ApiError:
    return ApiError(**r.json())


def test_health(client, core):
    core.ledger.record_gpu(None, provider="runpod", gpu_seconds=3600, usd_per_hour=0.69)
    r = client.get("/api/health")
    assert r.status_code == 200
    h = Health(**r.json())
    assert h.spend_today_usd == 0.69 and h.spend_cap_usd == 3.0 and h.gpu_seconds_today == 3600
    assert set(h.slots) == {"claude", "mac_heavy", "mac_light", "gpu"} and h.slots["gpu"].total == 1
    names = {c.name for c in h.checks}
    assert {"Database", "Python 3.11", "Spend cap", "Disk free", "GPU pods", "Sheets mirror"} <= names
    assert h.running_pods == [] and h.sheets_behind >= 1  # the cost event sits in the outbox


def test_create_list_get_episode(client, root):
    ep = Episode(**new_episode(client))
    assert ep.id.endswith("-swami-vivekananda") and ep.stage == "intake" and ep.state == "todo"
    assert ep.brief and ep.brief.guest_name.value == "Swami Vivekananda"
    assert len(ep.stages) == 26 and ep.last_event and ep.last_event.type == "episode.created"
    assert (root / "episodes" / ep.id / "brief.json").exists()
    assert [e["id"] for e in client.get("/api/episodes").json()] == [ep.id]
    assert client.get(f"/api/episodes/{ep.id}").json()["id"] == ep.id
    second = new_episode(client)
    assert second["id"] == ep.id + "-2"  # same guest, same day: no clash


def test_create_episode_validation_and_idempotency(client):
    r = client.post("/api/episodes", json={"brief": {"guest_name": {"value": "x"}, "nope": {}}}, headers=ORIGIN)
    assert r.status_code == 422 and err(r).code == "invalid_request"
    r = client.post("/api/episodes", json=brief("  "), headers=ORIGIN)
    assert r.status_code == 400 and err(r).code == "invalid_brief"
    h = {**ORIGIN, "Idempotency-Key": "req-1"}
    a = client.post("/api/episodes", json=brief("Tagore"), headers=h).json()
    b = client.post("/api/episodes", json=brief("Tagore"), headers=h)
    assert b.json()["id"] == a["id"] and b.headers.get("idempotent-replay") == "true"
    assert len(client.get("/api/episodes").json()) == 1


def test_get_missing_episode(client):
    r = client.get("/api/episodes/20261212-nobody")
    assert r.status_code == 404 and err(r).code == "episode_not_found"
    r = client.get("/api/nothing-here")
    assert r.status_code == 404 and err(r).code == "not_found"


def test_run_episode(client, core, graph_calls):
    ep = new_episode(client)
    r = client.post(f"/api/episodes/{ep['id']}/run", headers=ORIGIN)
    assert r.status_code == 200 and r.json()["state"] == "running"
    assert graph_calls == [("start", ep["id"]), ("run", ep["id"])]
    types = [e["type"] for e in client.get("/api/events", params={"episode_id": ep["id"]}).json()]
    assert types[0] == "graph.resumed"


def test_graph_advance_is_a_scheduler_job(client, core):
    eid = new_episode(client)["id"]
    client.post(f"/api/episodes/{eid}/run", headers=ORIGIN)
    queued = [j for j in core.queue.list(pool="mac_light", status="queued") if j.kind == "graph_advance"]
    assert [j.episode_id for j in queued] == [eid]  # start + run: one queued advance per episode


def test_gate_blind_pick_flow(client, core, root, graph_calls):
    ep = new_episode(client)
    eid = ep["id"]
    open_gate(core, eid)
    assert (root / "episodes" / eid / "gates" / "g3_script.claude.json").exists()  # written before asking
    g = Gate(**client.get(f"/api/episodes/{eid}/gates/g3_script").json())
    assert g.status == "open" and g.claude_pick is None and g.claude_reason is None  # blind
    inbox = client.get("/api/gates", params={"status": "open"}).json()
    assert [x["gate_id"] for x in inbox] == ["g3_script"] and inbox[0]["claude_pick"] is None

    r = client.post(f"/api/episodes/{eid}/gates/g3_script/pick", json={"quick_accept": True}, headers=ORIGIN)
    assert r.status_code == 400 and err(r).code == "quick_accept_not_allowed"  # G3 needs a blind pick
    r = client.post(f"/api/episodes/{eid}/gates/g3_script/pick", json={"option_id": "zz"}, headers=ORIGIN)
    assert r.status_code == 400 and err(r).code == "unknown_option"
    r = client.post(f"/api/episodes/{eid}/gates/g3_script/decide", json={"final": "a"}, headers=ORIGIN)
    assert r.status_code == 409 and err(r).code == "not_picked"

    g = Gate(**client.post(f"/api/episodes/{eid}/gates/g3_script/pick", json={"option_id": "a"},
                           headers=ORIGIN).json())
    assert g.status == "debating" and g.user_pick == "a" and g.claude_pick == "b" and g.agreed is False
    assert g.claude_reason == "b reads best aloud"
    again = client.post(f"/api/episodes/{eid}/gates/g3_script/pick", json={"option_id": "a"}, headers=ORIGIN)
    assert again.status_code == 200  # the same pick again is a harmless retry
    r = client.post(f"/api/episodes/{eid}/gates/g3_script/pick", json={"option_id": "c"}, headers=ORIGIN)
    assert r.status_code == 409 and err(r).code == "already_picked"

    g = Gate(**client.post(f"/api/episodes/{eid}/gates/g3_script/why", json={"text": "a is funnier"},
                           headers=ORIGIN).json())
    assert g.status == "debating" and g.rounds[0].who == "user"
    tasks = client.get("/api/claude-tasks", params={"status": "pending"}).json()
    assert len(tasks) == 1 and tasks[0]["kind"] == "gate_reply"
    r = client.post(f"/api/claude-tasks/{tasks[0]['id']}/complete", json={"output": {"text": "b has the fact"}},
                    headers=ORIGIN)
    assert r.status_code == 200 and r.json()["status"] == "done"
    g = Gate(**client.get(f"/api/episodes/{eid}/gates/g3_script").json())
    assert [x.who for x in g.rounds] == ["user", "claude"]

    g = Gate(**client.post(f"/api/episodes/{eid}/gates/g3_script/decide", json={"final": "a", "note": "owner wins"},
                           headers=ORIGIN).json())
    assert g.status == "decided" and g.final == "a" and g.decided_at
    decision = json.loads((root / "episodes" / eid / "gates" / "g3_script.decision.json").read_text())
    assert decision["final"] == "a" and decision["claude_pick"] == "b"
    assert ("gate", eid) in graph_calls and ("claude_task", eid) not in graph_calls  # a reply doesn't resume
    assert "final=a" in (root / "DECISIONS.md").read_text()  # the tmp root's DECISIONS.md
    r = client.post(f"/api/episodes/{eid}/gates/g3_script/decide", json={"final": "b"}, headers=ORIGIN)
    assert r.status_code == 409
    types = {e["type"] for e in client.get("/api/events", params={"type": "gate.*"}).json()}
    assert types == {"gate.opened", "gate.user_picked", "gate.claude_revealed", "gate.why", "gate.reply",
                     "gate.decided"}


def test_gate_quick_accept(client, core):
    eid = new_episode(client)["id"]
    open_gate(core, eid, "g1_brief", claude_pick="c")
    g = client.post(f"/api/episodes/{eid}/gates/g1_brief/pick", json={"quick_accept": True}, headers=ORIGIN).json()
    assert g["user_pick"] == "c" and g["agreed"] is True and g["quick_accept"] is True
    r = client.get(f"/api/episodes/{eid}/gates/g99")
    assert r.status_code == 404


def test_transcribe(client):
    r = client.post("/api/transcribe", files={"audio": ("brief.webm", b"x" * 2048, "audio/webm")},
                    data={"language": "en"}, headers=ORIGIN)
    assert r.status_code == 200 and r.json() == {"text": "heard 2048 bytes", "language": "en"}
    r = client.post("/api/transcribe", files={"audio": ("evil.exe", b"MZ", "application/octet-stream")},
                    headers=ORIGIN)
    assert r.status_code == 415 and err(r).code == "unsupported_type"


def test_manual_tasks(client, core, root, graph_calls):
    eid = new_episode(client)["id"]
    t, _ = core.graph_rt.manual.request(title="Guest portrait", prompt="photoreal portrait", episode_id=eid,
                                        stage="guest_look")
    assert [x["id"] for x in client.get("/api/manual-tasks").json()] == [t.id]
    r = client.post(f"/api/manual-tasks/{t.id}/done", headers=ORIGIN)
    assert r.status_code == 409 and err(r).code == "nothing_uploaded"
    r = client.post(f"/api/manual-tasks/{t.id}/upload", headers=ORIGIN,
                    files=[("files", ("a.png", b"\x89PNG1", "image/png")), ("files", ("../../b.png", b"\x89PNG2", "image/png"))])
    assert r.status_code == 200, r.text
    mt = ManualTask(**r.json())
    assert mt.status == "uploaded" and len(mt.uploads) == 2
    assert all(u.startswith(f"episodes/{eid}/manual/{t.id}/") for u in mt.uploads)
    assert (root / "episodes" / eid / "manual" / t.id / "b.png").read_bytes() == b"\x89PNG2"
    r = client.post(f"/api/manual-tasks/{t.id}/upload", headers=ORIGIN,
                    files=[("files", ("x.sh", b"rm -rf", "text/x-sh"))])
    assert r.status_code == 415
    assert client.post(f"/api/manual-tasks/{t.id}/done", headers=ORIGIN).json()["status"] == "approved"
    assert [c for c in graph_calls if c[0].startswith("manual")] == [("manual_upload", eid), ("manual_done", eid)]
    assert client.post("/api/manual-tasks/nope/done", headers=ORIGIN).status_code == 404


def test_events_list_filters_and_get(client, core):
    a = core.log.emit("stage.progress", actor="system", summary="a", episode_id="e1")
    b = core.log.emit("qa.passed", actor="system", summary="b", episode_id="e2")
    got = client.get("/api/events").json()
    assert [e["id"] for e in got][:2] == [b.id, a.id]
    assert [e["id"] for e in client.get("/api/events", params={"episode_id": "e1"}).json()] == [a.id]
    assert [e["id"] for e in client.get("/api/events", params={"type": "qa.*"}).json()] == [b.id]
    assert len(client.get("/api/events", params={"limit": 1}).json()) == 1
    assert client.get("/api/events", params={"limit": 0}).status_code == 422
    assert client.get(f"/api/events/{a.id}").json()["summary"] == "a"
    assert client.get("/api/events/01NOPE").status_code == 404


def test_claude_tasks(client, core, graph_calls):
    eid = new_episode(client)["id"]
    t, _ = core.graph_rt.queue.create(episode_id=eid, stage="research", kind="research",
                                      instructions="Find 10 sources", input={"n": 10})
    assert client.get("/api/claude-tasks", params={"status": "pending"}).json()[0]["id"] == t.id
    assert client.get("/api/claude-tasks", params={"status": "bogus"}).status_code == 422
    body = {"output": {"factsheet": "episodes/x/factsheet.json"}}
    assert client.post(f"/api/claude-tasks/{t.id}/complete", json=body, headers=ORIGIN).json()["status"] == "done"
    assert client.post(f"/api/claude-tasks/{t.id}/complete", json=body, headers=ORIGIN).status_code == 200  # same
    r = client.post(f"/api/claude-tasks/{t.id}/complete", json={"output": {"other": 1}}, headers=ORIGIN)
    assert r.status_code == 409 and err(r).code == "task_already_done"
    assert ("claude_task", eid) in graph_calls
    assert client.post("/api/claude-tasks/nope/complete", json=body, headers=ORIGIN).status_code == 404


def test_artifacts(client, root):
    eid = new_episode(client)["id"]
    (root / "episodes" / eid / "out").mkdir()
    (root / "episodes" / eid / "out" / "thumb.png").write_bytes(b"png")
    (root / "library" / "guests").mkdir()
    (root / "library" / "guests" / "x.json").write_text("{}")
    assert client.get(f"/api/artifacts/{eid}/out/thumb.png").content == b"png"
    assert client.get(f"/api/artifacts/{eid}/brief.json").json()["guest_name"]["value"] == "Swami Vivekananda"
    assert client.get("/api/artifacts/library/guests/x.json").json() == {}
    assert client.get(f"/api/artifacts/{eid}/missing.png").status_code == 404


def test_writes_carry_correlation_id(client, core):
    r = client.post("/api/episodes", json=brief("Kalam"), headers={**ORIGIN, "X-Correlation-ID": "cid-123"})
    assert r.headers["x-correlation-id"] == "cid-123"
    ev = client.get("/api/events", params={"type": "episode.created"}).json()[0]
    assert ev["correlation_id"] == "cid-123"


def test_site_fallback(make_app, root):
    from fastapi.testclient import TestClient

    from .conftest import BASE

    dist = root / "web" / "app" / "dist"
    with TestClient(make_app(), base_url=BASE) as c:
        assert c.get("/").status_code == 404  # not built yet
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>site</html>")
    (dist / "assets" / "app.js").write_text("js")
    with TestClient(make_app(), base_url=BASE) as c:
        assert c.get("/").text == "<html>site</html>"
        assert c.get("/episodes/abc").text == "<html>site</html>"  # SPA route
        assert c.get("/assets/app.js").text == "js"
