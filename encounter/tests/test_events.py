import pytest

from navura_core.contract import Brief, BriefField, EVENT_TYPES, GATES
from navura_core.db import connect
from navura_core.events import EventLog


@pytest.fixture
def log(tmp_path):
    return EventLog(connect(tmp_path / "t.db"))


def test_emit_list_and_subscribe(log):
    seen = []
    log.subscribe(seen.append)
    a = log.emit("episode.created", actor="user", summary="Brief saved", episode_id="e1")
    b = log.emit("stage.progress", actor="system", summary="x", episode_id="e2")
    assert [e.id for e in log.list()] == [b.id, a.id]  # newest first
    assert [e.id for e in log.list(episode_id="e1")] == [a.id]
    assert [e.id for e in log.list(since=a.id)] == [b.id]
    assert [e.id for e in log.list(type="stage.*")] == [b.id]
    assert seen == [a, b] and a.versions.get("git_sha") is not None


def test_step_success_and_failure(log):
    with log.step("e1", "research") as s:
        s.progress("half way")
        s.artifacts.append("episodes/e1/factsheet.json")
    types = [e.type for e in reversed(log.list())]
    assert types == ["stage.started", "stage.progress", "stage.completed"]
    assert log.list()[0].artifacts == ["episodes/e1/factsheet.json"]
    with pytest.raises(ValueError):
        with log.step("e1", "slices"):
            raise ValueError("boom")
    assert log.list()[0].type == "stage.failed" and log.list()[0].status == "error"


def test_large_payload_truncated(log):
    ev = log.emit("x", actor="system", summary="big", payload={"b": "x" * 40000})
    assert ev.payload == {"truncated": True, "bytes": ev.payload["bytes"]}


def test_contract_basics():
    assert len(GATES) == 11 and "gate.decided" in EVENT_TYPES
    b = Brief(guest_name=BriefField(value="Swami Vivekananda", source="user"))
    assert b.duration_min.value == 10 and b.num_shorts.value == 8
    with pytest.raises(Exception):
        Brief(guest_name=BriefField(value="x"), not_a_field=BriefField())


def test_since_and_order_follow_insert_order_within_one_millisecond(log, monkeypatch):
    import navura_core.events as ev_mod
    ids = iter(["01Z0000000000000000000000B", "01Z0000000000000000000000A"])  # 2nd sorts first as text
    monkeypatch.setattr(ev_mod, "ULID", lambda: next(ids))
    a = log.emit("x", actor="system", summary="first")
    b = log.emit("x", actor="system", summary="second")
    assert [e.id for e in log.list()] == [b.id, a.id]
    assert [e.id for e in log.list(since=a.id)] == [b.id]
