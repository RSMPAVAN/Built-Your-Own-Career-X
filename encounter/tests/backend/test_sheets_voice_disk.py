"""Sheets outbox (§15.4), ElevenLabs wrapper (fakes), disk guard, nightly backup."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from navura_core.backup import nightly_backup
from navura_core.cost_ledger import CostLedger
from navura_core.db import connect
from navura_core.disk import clean_episode, disk_status
from navura_core.elevenlabs_client import ElevenLabsClient, ElevenLabsError, NotEnoughCredits
from navura_core.events import EventLog
from navura_core.sheets_log import COLUMNS, SheetsWriter


class FakeAppsScript:
    """Behaves like Code.gs: checks the secret, skips seq <= LAST_SEQ, confirms last_seq."""

    def __init__(self, secret="s3cret"):
        self.secret = secret
        self.rows: list[dict] = []
        self.last_seq = 0
        self.down = False
        self.fail_next: list[int] = []  # status codes to return first
        self.posts = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.posts += 1
        if self.down:
            raise httpx.ConnectError("network down", request=request)
        if self.fail_next:
            return httpx.Response(self.fail_next.pop(0), text="Too Many Requests")
        body = json.loads(request.content)
        if body["secret"] != self.secret:
            return httpx.Response(200, json={"ok": False, "error": "unauthorised"})
        assert body["columns"] == COLUMNS
        new = [r for r in body["rows"] if r["seq"] > self.last_seq]
        self.rows += new
        self.last_seq = max([self.last_seq] + [r["seq"] for r in body["rows"]])
        return httpx.Response(200, json={"ok": True, "written": len(new), "last_seq": self.last_seq})


def make(tmp_path, fake, clock):
    w = SheetsWriter(url="https://script.google.com/macros/s/x/exec", secret="s3cret",
                     outbox=tmp_path / "sheets_outbox.jsonl", transport=httpx.MockTransport(fake.handler),
                     interval_s=30, backoff_base_s=30, clock=lambda: clock[0])
    log = EventLog(connect(tmp_path / "t.db"))
    log.subscribe(w.enqueue)
    return w, log


def test_rows_only_section_15_columns_no_payload(tmp_path):
    fake, clock = FakeAppsScript(), [0.0]
    w, log = make(tmp_path, fake, clock)
    log.emit("stage.completed", actor="system", summary="done", episode_id="e1", stage="research",
             duration_ms=1500, artifacts=["episodes/e1/factsheet.json"], payload={"secret_like": "never sent"})
    assert w.tick() == 1
    row = fake.rows[0]
    assert set(row) == {"seq", "day", "cells"} and len(row["cells"]) == 10
    assert row["cells"][1:8] == ["e1", "research", "stage.completed", "system", "ok", "done", 1.5]
    assert "never sent" not in json.dumps(row)
    assert len(row["day"]) == 10 and w.behind() == 0


def test_batches_every_30s_only_when_new(tmp_path):
    fake, clock = FakeAppsScript(), [0.0]
    w, log = make(tmp_path, fake, clock)
    assert w.tick() == 0 and fake.posts == 0  # nothing waiting: no call
    log.emit("a", actor="system", summary="a")
    assert w.tick() == 1 and fake.posts == 1  # first batch goes out at once
    for i in range(5):
        log.emit("b", actor="system", summary=str(i))
    clock[0] = 10
    assert w.tick() == 0 and fake.posts == 1  # within 30 s: wait
    clock[0] = 31
    assert w.tick() == 5 and fake.posts == 2  # one POST for the batch


def test_network_down_then_reconnect_fills_in_order(tmp_path):
    fake, clock = FakeAppsScript(), [0.0]
    w, log = make(tmp_path, fake, clock)
    fake.down = True
    emitted = []
    for minute in range(6):
        for i in range(3):
            emitted.append(log.emit("stage.progress", actor="system", summary=f"m{minute}-{i}").id)
        clock[0] += 10
        w.tick()
    assert fake.rows == [] and w.behind() == 18 and w.last_error
    fake.down = False
    clock[0] += 1000
    w.tick()
    assert [r["cells"][9] for r in fake.rows] == emitted  # every row, in order
    assert [r["seq"] for r in fake.rows] == list(range(1, 19)) and w.behind() == 0


def test_forced_429_retries_without_loss(tmp_path):
    fake, clock = FakeAppsScript(), [0.0]
    w, log = make(tmp_path, fake, clock)
    ids = [log.emit("x", actor="system", summary=str(i)).id for i in range(4)]
    fake.fail_next = [429, 429, 500]
    assert w.tick() == 0  # 429
    clock[0] += 29
    assert w.tick() == 0 and fake.posts == 1  # still backing off (30 s)
    clock[0] += 2
    w.tick()  # 429 again -> 60 s backoff
    clock[0] += 61
    w.tick()  # 500 -> 120 s
    clock[0] += 121
    assert w.tick() == 4
    assert [r["cells"][9] for r in fake.rows] == ids and w.behind() == 0 and fake.posts == 4


def test_lost_reply_resend_is_deduplicated(tmp_path):
    fake, clock = FakeAppsScript(), [0.0]
    w, log = make(tmp_path, fake, clock)
    for i in range(3):
        log.emit("x", actor="system", summary=str(i))
    orig = fake.handler

    def lose_reply(req):
        orig(req)  # the script wrote the rows ...
        raise httpx.ReadTimeout("reply lost", request=req)  # ... but we never heard back

    w._http = httpx.Client(transport=httpx.MockTransport(lose_reply))
    w.tick()
    assert len(fake.rows) == 3 and w.behind() == 3
    w._http = httpx.Client(transport=httpx.MockTransport(orig))
    clock[0] += 100
    w.tick()
    assert len(fake.rows) == 3 and w.behind() == 0  # resent, skipped by seq: no duplicates


def test_script_error_and_bad_secret_keep_rows(tmp_path):
    fake, clock = FakeAppsScript(secret="other"), [0.0]
    w, log = make(tmp_path, fake, clock)
    log.emit("x", actor="system", summary="x")
    w.tick()
    assert w.behind() == 1 and "unauthorised" in (w.last_error or "")


def test_outbox_survives_restart_and_concurrent_enqueue(tmp_path):
    fake, clock = FakeAppsScript(), [0.0]
    w, log = make(tmp_path, fake, clock)
    threads = [threading.Thread(target=lambda: [log.emit("x", actor="system", summary="t") for _ in range(20)])
               for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    w2 = SheetsWriter(url="https://x", secret="s3cret", outbox=tmp_path / "sheets_outbox.jsonl",
                      transport=httpx.MockTransport(fake.handler), clock=lambda: 0.0)
    assert w2.behind() == 80
    w2.max_batch = 1000
    w2.tick()
    assert sorted(r["seq"] for r in fake.rows) == list(range(1, 81))


def test_disabled_writer_keeps_outbox(tmp_path):
    w = SheetsWriter(url=None, secret=None, outbox=tmp_path / "o.jsonl")
    log = EventLog(connect(tmp_path / "t.db"))
    log.subscribe(w.enqueue)
    log.emit("x", actor="system", summary="x")
    assert not w.enabled and w.tick() == 0 and w.behind() == 1


def test_code_gs_contract():
    gs = (Path(__file__).resolve().parents[2] / "navura_core" / "sheets_log" / "Code.gs").read_text()
    for needle in ("function doPost", "LOG_SECRET", "LockService", "LAST_SEQ", "setValues", "Daily summary",
                   "setFrozenRows", "setBackgrounds", "last_seq"):
        assert needle in gs
    for c in COLUMNS:
        assert f"'{c}'" in gs


# ---- ElevenLabs ------------------------------------------------------------------------


def eleven(tmp_path, handler, **kw):
    log = EventLog(connect(tmp_path / "t.db"))
    led = CostLedger(log, cap_usd=3)
    return ElevenLabsClient("test-key", ledger=led, transport=httpx.MockTransport(handler), sleep=lambda s: None,
                            **kw), log


def test_eleven_tts_credits_and_cost(tmp_path):
    seen = []

    def h(req):
        seen.append((req.method, req.url.path, req.headers.get("xi-api-key")))
        if req.url.path == "/v1/user/subscription":
            return httpx.Response(200, json={"tier": "starter", "character_limit": 30000, "character_count": 100})
        return httpx.Response(200, content=b"ID3audio")

    c, log = eleven(tmp_path, h)
    assert c.credits_left() == 29900 and c.concurrency() == 3
    out = c.tts("voice123", "Hello there", tmp_path / "a.mp3", episode_id="e1")
    assert out.read_bytes() == b"ID3audio" and c.credits_left() == 29889
    ev = log.list(type="cost.voice")[0]
    assert ev.payload["units"] == 11 and ev.payload["usd"] == pytest.approx(11 * 5 / 30000, abs=1e-6)
    assert "test-key" not in json.dumps(ev.model_dump())
    assert ("POST", "/v1/text-to-speech/voice123", "test-key") in seen


def test_eleven_not_enough_credits(tmp_path):
    c, _ = eleven(tmp_path, lambda r: httpx.Response(200, json={"character_limit": 10, "character_count": 5}))
    with pytest.raises(NotEnoughCredits):
        c.tts("v", "this is too long", tmp_path / "x.mp3")


def test_eleven_retries_429_then_errors(tmp_path):
    calls = {"n": 0}

    def h(req):
        if req.url.path == "/v1/user/subscription":
            return httpx.Response(200, json={"character_limit": 1000, "character_count": 0})
        calls["n"] += 1
        return httpx.Response(429) if calls["n"] < 3 else httpx.Response(200, content=b"ok")

    c, _ = eleven(tmp_path, h, concurrency=2)
    c.tts("v", "hi", tmp_path / "x.mp3")
    assert calls["n"] == 3

    c2, _ = eleven(tmp_path, lambda r: httpx.Response(401, json={"detail": {"message": "bad test-key"}}))
    with pytest.raises(ElevenLabsError) as e:
        c2.credits_left()
    assert "test-key" not in str(e.value)
    ok, detail, left = c2.health()
    assert not ok and left is None
    assert ElevenLabsClient(None).health()[0] is False


def test_eleven_queue_limits_concurrency(tmp_path):
    active, peak = [0], [0]
    lock = threading.Lock()
    import time

    def h(req):
        if req.url.path == "/v1/user/subscription":
            return httpx.Response(200, json={"tier": "free", "character_limit": 10**6, "character_count": 0})
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.03)
        with lock:
            active[0] -= 1
        return httpx.Response(200, content=b"a")

    c, _ = eleven(tmp_path, h)
    ts = [threading.Thread(target=c.tts, args=("v", "hi", tmp_path / f"{i}.mp3")) for i in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert peak[0] == 2  # free tier: 2 at a time, the rest wait in the queue


# ---- disk guard + backup --------------------------------------------------------------------


def test_disk_status_and_clean(tmp_path, monkeypatch):
    import navura_core.disk as disk

    eid = "20261212-alpha"
    raw = tmp_path / "episodes" / eid / "clips" / "raw"
    raw.mkdir(parents=True)
    (raw / "a.mp4").write_bytes(b"x" * 1000)
    with pytest.raises(PermissionError):
        clean_episode(tmp_path, eid)
    (tmp_path / "episodes" / eid / "gates").mkdir()
    (tmp_path / "episodes" / eid / "gates" / "release.decision.json").write_text("{}")
    assert clean_episode(tmp_path, eid, dry_run=True).freed_bytes == 1000 and raw.exists()
    res = clean_episode(tmp_path, eid)
    assert res.freed_bytes == 1000 and not raw.exists()
    with pytest.raises(ValueError):
        clean_episode(tmp_path, "../etc")
    monkeypatch.setattr(disk, "free_gb", lambda p: 50.0)
    assert disk_status(tmp_path)[0] == "amber"
    monkeypatch.setattr(disk, "free_gb", lambda p: 10.0)
    assert disk_status(tmp_path)[0] == "red"


def test_nightly_backup_and_prune(tmp_path):
    root, dest = tmp_path / "proj", tmp_path / "icloud"
    (root / "data").mkdir(parents=True)
    conn = connect(root / "data" / "encounter.db")
    EventLog(conn).emit("x", actor="system", summary="kept")
    (root / "library" / "guests").mkdir(parents=True)
    (root / "library" / "guests" / "g.json").write_text("{}")
    for eid, approved in (("20261212-alpha", True), ("20261212-bravo", False)):
        (root / "episodes" / eid / "out").mkdir(parents=True)
        (root / "episodes" / eid / "out" / "ep.mp4").write_bytes(b"v")
        (root / "episodes" / eid / "clips" / "raw").mkdir(parents=True)
        (root / "episodes" / eid / "clips" / "raw" / "r.mp4").write_bytes(b"raw")
        if approved:
            (root / "episodes" / eid / "gates").mkdir()
            (root / "episodes" / eid / "gates" / "release.decision.json").write_text("{}")
    now = datetime(2026, 12, 12, 0, 0, tzinfo=timezone.utc)
    for d in range(20):  # old backups
        (dest / (now - timedelta(days=d + 1)).strftime("%Y-%m-%d")).mkdir(parents=True)
    res = nightly_backup(root, dest, now=now)
    f = res.folder
    assert (f / "library" / "guests" / "g.json").exists()
    assert (f / "episodes" / "20261212-alpha" / "out" / "ep.mp4").exists()
    assert not (f / "episodes" / "20261212-bravo").exists() and not list(f.rglob("r.mp4"))
    rows = sqlite3.connect(f / "data" / "encounter.db").execute("SELECT summary FROM events").fetchall()
    assert rows == [("kept",)]
    kept = sorted(p.name for p in dest.iterdir() if p.is_dir())
    assert len(kept) == 15 and kept[-1] == "2026-12-12"  # today + 14 days
