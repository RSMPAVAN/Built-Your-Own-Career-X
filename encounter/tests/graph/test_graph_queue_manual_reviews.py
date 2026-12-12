"""Claude task queue, manual tasks and reviews, without the graph."""

import pytest
from pydantic import BaseModel

from navura_core.claude_queue import ClaudeQueue, TaskError
from navura_core.db import connect
from navura_core.events import EventLog
from navura_core.manual_tasks import ManualTaskError, ManualTasks
from navura_core.reviews import Reviews, SelfReviewError


@pytest.fixture
def log(tmp_path):
    return EventLog(connect(tmp_path / "q.db"))


def evtypes(log):
    return [e.type for e in reversed(log.list(limit=1000))]


def test_queue_lifecycle(log):
    q = ClaudeQueue(log.conn, log)
    t, created = q.create(episode_id="e1", stage="research", kind="research", instructions="do it",
                          input={"x": 1}, key="e1/research/r0")
    assert created and t.status == "pending" and t.input == {"x": 1}
    again, created2 = q.create(episode_id="e1", stage="research", kind="research", instructions="do it",
                               key="e1/research/r0")
    assert not created2 and again.id == t.id  # idempotent on key (node re-runs on resume)
    assert q.next_pending().id == t.id
    c = q.claim(slot=1)
    assert c.id == t.id and c.status == "claimed" and c.claimed_at
    assert q.claimed_by_slot(1).id == t.id
    with pytest.raises(TaskError):
        q.claim(t.id)
    d = q.complete(t.id, {"facts": []})
    assert d.status == "done" and d.output == {"facts": []} and d.completed_at
    with pytest.raises(TaskError):
        q.complete(t.id, {})
    assert evtypes(log) == ["claude.task_created", "claude.task_claimed", "claude.task_completed"]
    assert [x.id for x in q.list(status="done")] == [t.id]


def test_one_claimed_task_per_episode(log):
    q = ClaudeQueue(log.conn, log)
    a, _ = q.create(episode_id="e1", stage="s", kind="k", instructions="")
    q.create(episode_id="e1", stage="s", kind="k", instructions="")
    c, _ = q.create(episode_id="e2", stage="s", kind="k", instructions="")
    q.claim(a.id, slot=1)
    assert q.next_pending().id == c.id  # e1 already has a claimed task (§23.2)
    with pytest.raises(TaskError):
        q.get("nope")
    with pytest.raises(TaskError):
        q.complete(c.id, "not a dict")


def test_manual_task_lifecycle(log, tmp_path):
    m = ManualTasks(log.conn, log, tmp_path)
    t, created = m.request(episode_id="e1", stage="studio_adapter", title="Outfit", prompt="p", key="k1")
    assert created and t.status == "requested" and t.kind == "nano_banana"
    assert m.request(episode_id="e1", stage="studio_adapter", title="Outfit", prompt="p", key="k1")[1] is False
    with pytest.raises(ManualTaskError):
        m.approve(t.id)
    with pytest.raises(ManualTaskError):
        m.upload(t.id, [])
    bad = tmp_path / "x.exe"; bad.write_bytes(b"x")
    with pytest.raises(ManualTaskError):
        m.upload(t.id, [bad])
    img = tmp_path / "look.png"; img.write_bytes(b"png")
    u = m.upload(t.id, [img])
    assert u.status == "uploaded" and u.uploads == [f"episodes/e1/manual/{t.id}/look.png"]
    assert (tmp_path / u.uploads[0]).read_bytes() == b"png"
    assert m.approve(t.id).status == "approved"
    assert evtypes(log) == ["manual.requested", "manual.uploaded", "manual.approved"]


class Thing(BaseModel):
    n: int


def test_reviews_events_and_no_self_review(log):
    r = Reviews(log)
    with pytest.raises(SelfReviewError):
        r.request(episode_id="e1", stage="script", work="script", author="head-writer", reviewers=["head-writer"])
    with pytest.raises(SelfReviewError):
        r.record(episode_id="e1", stage="assemble", work="rough_cut", author=["editor", "motion-designer"],
                 reviewer="motion-designer", passed=True)
    r.request(episode_id="e1", stage="script", work="script", author="head-writer", reviewers=["script-editor"])
    r.record(episode_id="e1", stage="script", work="script", author="head-writer", reviewer="script-editor",
             passed=False, findings=["l3 too long"])
    r.record(episode_id="e1", stage="script", work="script", author="head-writer", reviewer="script-editor",
             passed=True)
    assert evtypes(log) == ["review.requested", "review.changes_requested", "review.passed"]
    assert log.list(type="review.changes_requested")[0].payload["findings"] == ["l3 too long"]


def test_schema_failure_is_changes_requested_not_crash(log, tmp_path):
    r = Reviews(log)
    assert r.validate(episode_id="e1", stage="s", work="thing", author="a", model=Thing, data={"n": 1}).passed
    res = r.validate(episode_id="e1", stage="s", work="thing", author="a", model=Thing, data={"n": "x"})
    assert not res.passed and res.findings and res.reviewer == "schema"
    p = tmp_path / "broken.json"; p.write_text("{not json")
    assert not r.validate(episode_id="e1", stage="s", work="thing", author="a", model=Thing, path=p).passed
    assert evtypes(log) == ["review.changes_requested", "review.changes_requested"]
