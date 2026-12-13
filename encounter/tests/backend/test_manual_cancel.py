"""Manual task cancel (owner skipped work, e.g. plates the owner decided not to make)."""
import pytest

from navura_core.db import connect
from navura_core.events import EventLog
from navura_core.manual_tasks import ManualTaskError, ManualTasks


@pytest.fixture
def mt(tmp_path):
    conn = connect(tmp_path / "t.db")
    log = EventLog(conn)
    return ManualTasks(conn, log, tmp_path), log


def test_cancel_closes_and_rerequest_reopens(mt):
    m, log = mt
    t, created = m.request(title="plate", prompt="p", key="m4:x:A3")
    assert created
    c = m.cancel(t.id, "owner skipped close angles")
    assert c.status == "cancelled"
    assert any(e.type == "manual.cancelled" for e in log.list())
    with pytest.raises(ManualTaskError):
        m.cancel(t.id, "again")
    with pytest.raises(ManualTaskError):
        m.upload(t.id, [])
    t2, created2 = m.request(title="plate v2", prompt="p2", key="m4:x:A3")
    assert created2 and t2.id == t.id and t2.status == "requested" and t2.title == "plate v2"


def test_open_ids_with_key_prefix_is_literal(mt):
    m, _ = mt
    a, _ = m.request(title="a", prompt="p", key="m4:grey_blazer:A1")
    m.request(title="b", prompt="p", key="m4:greyXblazer:A1")  # '_' must not act as a wildcard
    assert m.open_ids_with_key_prefix("m4:grey_blazer:") == [a.id]
