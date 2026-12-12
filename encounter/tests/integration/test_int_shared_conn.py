"""db.SharedConnection: one connection for every thread of the process."""

from __future__ import annotations

import threading
import time

from navura_core.db import connect_shared
from navura_core.events import EventLog


def test_other_threads_never_land_inside_a_transaction(tmp_path):
    conn = connect_shared(tmp_path / "x.db")
    conn.execute("CREATE TABLE t (v TEXT)")
    log = EventLog(conn)
    began = threading.Event()

    def tx():
        conn.execute("BEGIN IMMEDIATE")
        began.set()
        conn.execute("INSERT INTO t VALUES ('rolled back')")
        time.sleep(0.2)
        conn.execute("ROLLBACK")

    a = threading.Thread(target=tx)
    a.start()
    began.wait(2)
    ev = log.emit("stage.progress", actor="system", summary="from another thread")  # waits for the ROLLBACK
    a.join()
    assert conn.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 0
    assert log.get(ev.id) is not None  # not swallowed by the other thread's rollback
    rows = conn.execute("SELECT v FROM t")
    assert rows.fetchall() == [] and rows.fetchone() is None
    conn.close()
