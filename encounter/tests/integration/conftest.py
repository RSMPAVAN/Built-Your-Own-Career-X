"""Integration fixtures: the real app (FastAPI + scheduler + M3 GraphRuntime) on a tmp root.

Nothing calls the network: no GPU providers, Sheets off, a fake doctor and transcriber.
The owner is played through the HTTP API; Claude's answers come from
`verticals/encounter/stub_claude.py`, sent through `POST /api/claude-tasks/{id}/complete`.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from navura_core.contract import ClaudeTask, Gate
from navura_core.doctor import Result
from navura_core.envfile import PROJECT_ROOT
from verticals.encounter.stub_claude import answer

ORIGIN = {"Origin": "http://127.0.0.1:8787"}
BASE = "http://127.0.0.1:8787"
REAL_DECISIONS = PROJECT_ROOT / "DECISIONS.md"


class FakeTranscriber:
    def transcribe(self, path: Path, language: str | None = None):
        from navura_core.contract import Transcript

        return Transcript(text="stub", language=language or "en")


def fake_doctor():
    return [Result("Python 3.11", 0, "green", "3.11")]


def _digest(p: Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


@pytest.fixture
def root(tmp_path: Path):
    for d in ("data", "episodes", "library"):
        (tmp_path / d).mkdir()
    before = _digest(REAL_DECISIONS)
    yield tmp_path
    assert _digest(REAL_DECISIONS) == before, "a test wrote to the real DECISIONS.md"


@pytest.fixture
def make_app(root: Path):
    from web.api.app import Settings, build_core, create_app

    def make(**settings_kw: Any):
        kw = dict(root=root, env={"SPEND_CAP_USD_PER_DAY": "3"}, background=True, sse_close_after_idle_s=0.4,
                  sse_poll_s=0.02, scheduler_poll_s=0.02, shutdown_wait_s=10)
        kw.update(settings_kw)
        settings = Settings(**kw)
        core = build_core(settings, doctor=fake_doctor, providers=[], bridge_kw={"poll_s": 0, "sleep": lambda s: None},
                          transcriber=FakeTranscriber())
        return create_app(settings, core=core)

    return make


@pytest.fixture
def client(make_app):
    with TestClient(make_app(), base_url=BASE) as c:
        yield c


def brief(name: str) -> dict:
    return {"brief": {"guest_name": {"value": name, "source": "user"}}}


def create_episode(client: TestClient, name: str) -> str:
    r = client.post("/api/episodes", json=brief(name), headers=ORIGIN)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def wait_for(fn: Callable[[], Any], timeout: float = 20.0, what: str = "condition") -> Any:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for {what}")


class Owner:
    """Plays the owner through the API and answers Claude tasks with the stub answers.

    `disagree_at`: gates where the owner blind-picks an option other than Claude's, asks
    "why" once, gets Claude's reply, then keeps their own pick (user wins ties, §9)."""

    def __init__(self, client: TestClient, root: Path, disagree_at: tuple[str, ...] = ("g3_script",)):
        self.client, self.root, self.disagree_at = client, root, disagree_at
        self.seen_blind: list[str] = []
        self.log: list[str] = []

    def work(self, eid: str) -> dict[str, Any] | None:
        c = self.client
        ep = c.get(f"/api/episodes/{eid}").json()
        if ep["state"] == "done":
            return {"done": ep}
        tasks = [t for t in c.get("/api/claude-tasks", params={"status": "pending"}).json() if t["episode_id"] == eid]
        if tasks:
            return {"task": tasks[0]}
        for g in c.get("/api/gates", params={"status": "open"}).json():
            if g["episode_id"] != eid:
                continue
            if g["status"] == "debating" and g["rounds"] and g["rounds"][-1]["who"] == "user":
                continue  # waiting for Claude's reply task
            return {"gate": g}
        manual = [m for m in c.get("/api/manual-tasks").json() if m["episode_id"] == eid and m["status"] == "requested"]
        if manual:
            return {"manual": manual[0]}
        return None

    def step(self, eid: str, timeout: float = 20.0, until: Callable[[], bool] | None = None) -> bool:
        """Do one owner/Claude action for `eid`. False once the episode is done (or `until()` holds)."""
        def look() -> dict[str, Any] | None:
            w = self.work(eid)  # look first, then test `until`: what we saw can't overtake it
            return {"until": True} if until and until() else w
        w = wait_for(look, timeout, f"{eid} to need something")
        c = self.client
        if "done" in w or "until" in w:
            return False
        if "task" in w:
            t = ClaudeTask(**w["task"])
            r = c.post(f"/api/claude-tasks/{t.id}/complete", json={"output": answer(t, self.root)}, headers=ORIGIN)
            assert r.status_code == 200, r.text
            self.log.append(f"claude:{t.kind}:{t.stage}")
        elif "gate" in w:
            self._gate(Gate(**w["gate"]))
        else:
            m = w["manual"]
            r = c.post(f"/api/manual-tasks/{m['id']}/upload", headers=ORIGIN,
                       files=[("files", ("outfit.png", b"\x89PNG stub", "image/png"))])
            assert r.status_code == 200, r.text
            self.log.append(f"manual:{m['stage']}")
        return True

    def _gate(self, g: Gate) -> None:
        c, url = self.client, f"/api/episodes/{g.episode_id}/gates/{g.gate_id}"
        if g.status == "open":
            blind = Gate(**c.get(url).json())
            assert blind.claude_pick is None and blind.claude_reason is None, "Claude's pick leaked before the pick"
            self.seen_blind.append(g.gate_id)
            ids = [o.option_id for o in g.options]
            if g.gate_id in self.disagree_at:
                body = {"option_id": ids[1]}  # the stub Claude picks the first option
            elif g.quick_accept_allowed:
                body = {"quick_accept": True}
            else:
                body = {"option_id": ids[0]}
            picked = Gate(**c.post(f"{url}/pick", json=body, headers=ORIGIN).json())
            assert picked.claude_pick is not None and picked.claude_reason  # revealed after the pick
            self.log.append(f"pick:{g.gate_id}")
            return
        if g.status == "debating" and not g.rounds:
            r = c.post(f"{url}/why", json={"text": "my option has the stronger hook"}, headers=ORIGIN)
            assert r.status_code == 200, r.text
            self.log.append(f"why:{g.gate_id}")
            return
        r = c.post(f"{url}/decide", json={"final": g.user_pick}, headers=ORIGIN)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "decided"
        self.log.append(f"decide:{g.gate_id}")

    def drive(self, eid: str, *, until: Callable[[], bool] | None = None, max_steps: int = 400) -> None:
        for _ in range(max_steps):
            if not self.step(eid, until=until):
                return
        raise AssertionError(f"{eid} did not finish in {max_steps} steps")


def sse_events(client: TestClient, *, last_event_id: str, episode_id: str | None = None) -> list[dict]:
    """Read /api/events/stream from `last_event_id` until it goes idle (test setting)."""
    params = {"last_event_id": last_event_id}
    if episode_id:
        params["episode_id"] = episode_id
    out, data = [], None
    with client.stream("GET", "/api/events/stream", params=params) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("data:"):
                data = line[5:].strip()
            elif line == "" and data:
                out.append(json.loads(data))
                data = None
    return out
