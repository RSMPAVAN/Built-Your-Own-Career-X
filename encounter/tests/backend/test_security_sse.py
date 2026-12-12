"""Origin/Host checks (§14.5), path traversal (§21.6), SSE format and Last-Event-ID resume."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from navura_core.artifacts import UnsafePath, resolve_artifact, safe_join

from .conftest import BASE, ORIGIN, brief, new_episode


@pytest.mark.parametrize("origin", [None, "http://evil.example", "http://127.0.0.1:9999", "null"])
def test_cross_origin_write_rejected(client, origin):
    h = {"Origin": origin} if origin else {}
    r = client.post("/api/episodes", json=brief(), headers=h)
    assert r.status_code == 403 and r.json()["code"] == "cross_origin"
    assert client.get("/api/episodes").json() == []  # nothing was written


@pytest.mark.parametrize("origin", ["http://127.0.0.1:8787", "http://localhost:8787", "http://localhost:5173",
                                    "http://127.0.0.1:5173"])
def test_allowed_origins(client, origin):
    assert client.post("/api/episodes", json=brief(), headers={"Origin": origin}).status_code == 200


def test_reads_need_no_origin(client):
    assert client.get("/api/episodes").status_code == 200


@pytest.mark.parametrize("base", ["http://evil.example", "http://attacker.com:8787", "http://192.168.1.5:8787",
                                  "http://testserver"])
def test_bad_host_rejected(app, base):
    with TestClient(app, base_url=base) as c:
        r = c.get("/api/health")
        assert r.status_code == 403 and r.json()["code"] == "bad_host"
        r = c.post("/api/episodes", json=brief(), headers=ORIGIN)
        assert r.status_code == 403


def test_path_traversal(client, root):
    eid = new_episode(client)["id"]
    (root / "secret.txt").write_text("top secret")
    (root / "data" / "x.txt").write_text("db")
    for bad in [f"/api/artifacts/{eid}/%2e%2e/%2e%2e/secret.txt", f"/api/artifacts/{eid}/..%2f..%2fsecret.txt",
                "/api/artifacts/library/%2e%2e/data/x.txt", f"/api/artifacts/{eid}/%2Fetc%2Fpasswd"]:
        r = client.get(bad)
        assert r.status_code in (400, 404), bad
        assert "secret" not in r.text and r.text != "db"
    r = client.get("/api/artifacts/..%2fdata/x.txt")
    assert r.status_code in (400, 404) and r.text != "db"
    r = client.get("/api/artifacts/data/x.txt")  # scope must be an episode id or 'library'
    assert r.status_code == 400 and r.json()["code"] == "unsafe_path"
    # a symlink inside the episode that points outside is refused too
    os.symlink(root / "secret.txt", root / "episodes" / eid / "link.txt")
    r = client.get(f"/api/artifacts/{eid}/link.txt")
    assert r.status_code == 400 and "secret" not in r.text


def test_safe_join_unit(tmp_path):
    (tmp_path / "a").mkdir()
    assert safe_join(tmp_path, "a/b.txt") == (tmp_path / "a" / "b.txt").resolve()
    for bad in ["../x", "a/../../x", "/etc/passwd", "", "a\x00b", "C:/x", "a\\..\\..\\x"]:
        with pytest.raises(UnsafePath):
            safe_join(tmp_path, bad)
    with pytest.raises(UnsafePath):
        resolve_artifact(tmp_path, "not-an-id", "x")


def _parse_sse(text: str) -> list[dict]:
    out, cur = [], {}
    for line in text.splitlines():
        if not line.strip():
            if cur:
                out.append(cur)
                cur = {}
            continue
        if line.startswith(":"):
            out.append({"comment": line[1:].strip()})
            continue
        k, _, v = line.partition(":")
        cur[k] = v[1:] if v.startswith(" ") else v
    if cur:
        out.append(cur)
    return out


def test_sse_resume_from_last_event_id(client, core):
    evs = [core.log.emit("stage.progress", actor="system", summary=f"n{i}", episode_id="e1") for i in range(5)]
    with client.stream("GET", "/api/events/stream", headers={"Last-Event-ID": evs[1].id}) as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    msgs = [m for m in _parse_sse(body) if "id" in m]
    assert [m["id"] for m in msgs] == [e.id for e in evs[2:]]  # exactly the missed ones, in order
    assert all(m["event"] == "event" for m in msgs)
    import json

    assert json.loads(msgs[0]["data"])["summary"] == "n2"


def test_sse_episode_filter_and_query_resume(client, core):
    a = core.log.emit("x.a", actor="system", summary="a", episode_id="e1")
    core.log.emit("x.b", actor="system", summary="b", episode_id="e2")
    c = core.log.emit("x.c", actor="system", summary="c", episode_id="e1")
    with client.stream("GET", "/api/events/stream", params={"episode_id": "e1", "last_event_id": a.id}) as r:
        msgs = [m for m in _parse_sse("".join(r.iter_text())) if "id" in m]
    assert [m["id"] for m in msgs] == [c.id]


def test_sse_without_last_id_sends_only_new(client, core):
    core.log.emit("old", actor="system", summary="old")
    with client.stream("GET", "/api/events/stream") as r:
        body = "".join(r.iter_text())
    assert [m for m in _parse_sse(body) if "id" in m] == []


def test_sse_same_millisecond_order():
    """Rowid cursor keeps emit order even when ULIDs from one millisecond sort differently."""
    from navura_core.db import connect
    from navura_core.events import EventLog
    from web.api.sse import _cursor_for, fetch_after

    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        log = EventLog(connect(Path(d) / "t.db"))
        evs = [log.emit("t", actor="system", summary=str(i)) for i in range(200)]
        cur = _cursor_for(log.conn, evs[99].id, None)
        got = [row["id"] for _, row in fetch_after(log.conn, cur, None)]
        assert got == [e.id for e in evs[100:]]


@pytest.mark.asyncio
async def test_sse_ping_comment(make_app):
    """`: ping` comment lines keep the stream alive (15 s in production)."""
    import httpx

    from web.api.app import Settings  # noqa: F401

    app = make_app(ping_s=0.1)
    app.state.core.settings.sse_close_after_idle_s = 0.4
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=BASE) as c:
        async with c.stream("GET", "/api/events/stream") as r:
            body = ""
            async for chunk in r.aiter_text():
                body += chunk
    assert ": ping" in body
