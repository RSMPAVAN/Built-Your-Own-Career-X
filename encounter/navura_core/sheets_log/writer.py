"""Google Sheets log mirror writer (spec §15.3).

- Every event becomes one row (only the §15.1 columns) appended to an on-disk outbox,
  `data/sheets_outbox.jsonl`, with a monotonic `seq`. Enqueueing never blocks the pipeline.
- A background task sends one batch at most every 30 s, only when rows are waiting,
  as one HTTPS POST to the Apps Script web app (`Code.gs`).
- Rows leave the outbox only after the script confirms them (`last_seq`), so after a
  network error, a non-200 or a script error nothing is lost and rows go out in order.
  The script skips rows with `seq <= LAST_SEQ`, so a resend after a lost reply is harmless.
- Failures back off exponentially (30 s, 60 s, ... up to 15 min).

Never sends secrets, tokens, file contents or full payloads.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from navura_core.artifacts import atomic_write_text, file_lock
from navura_core.contract import Event
from navura_core.cost_ledger import IST
from navura_core.envfile import PROJECT_ROOT

log = logging.getLogger("navura.sheets")

DEFAULT_OUTBOX = PROJECT_ROOT / "data" / "sheets_outbox.jsonl"
COLUMNS = ["Time (IST)", "Episode", "Stage", "Event type", "Actor", "Status", "Summary",
           "Duration (s)", "Artifacts", "Event ID"]
SUMMARY_MAX = 500
ARTIFACTS_MAX = 500


def event_to_row(ev: Event, seq: int) -> dict[str, Any]:
    """One §15.1 row. `day` picks the tab; `usd`/`gpu_seconds` feed only the Daily summary."""
    from datetime import datetime

    ts = datetime.fromisoformat(ev.ts.replace("Z", "+00:00")).astimezone(IST)
    row: dict[str, Any] = {
        "seq": seq,
        "day": ts.strftime("%Y-%m-%d"),
        "cells": [
            ts.strftime("%H:%M:%S"),
            ev.episode_id or "",
            ev.stage or "",
            ev.type,
            ev.actor,
            ev.status,
            ev.summary[:SUMMARY_MAX],
            round(ev.duration_ms / 1000, 1) if ev.duration_ms is not None else "",
            ", ".join(ev.artifacts)[:ARTIFACTS_MAX],
            ev.id,
        ],
    }
    if ev.type.startswith("cost."):
        try:
            row["usd"] = float(ev.payload.get("usd") or 0)
            row["gpu_seconds"] = float(ev.payload.get("gpu_seconds") or 0)
        except (TypeError, ValueError):
            pass
    return row


class SheetsWriter:
    def __init__(self, *, url: str | None, secret: str | None, enabled: bool = True,
                 outbox: Path = DEFAULT_OUTBOX, transport: httpx.BaseTransport | None = None,
                 interval_s: float = 30.0, max_batch: int = 500, backoff_base_s: float = 30.0,
                 backoff_max_s: float = 900.0, timeout_s: float = 30.0,
                 clock: Callable[[], float] = time.monotonic):
        self.url = url
        self.secret = secret
        self.enabled = enabled and bool(url) and bool(secret)
        self.outbox = Path(outbox)
        self.state_path = self.outbox.with_suffix(".state.json")
        self.interval_s = interval_s
        self.max_batch = max_batch
        self.backoff_base_s = backoff_base_s
        self.backoff_max_s = backoff_max_s
        self.clock = clock
        self._http = httpx.Client(transport=transport, timeout=timeout_s, follow_redirects=True)
        self._lock = threading.Lock()
        self._last_send = float("-inf")
        self._next_try = float("-inf")
        self._fails = 0
        self.last_error: str | None = None
        self.outbox.parent.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(cls, env: dict[str, str], **kw: Any) -> "SheetsWriter":
        return cls(url=env.get("SHEETS_LOG_URL"), secret=env.get("SHEETS_LOG_SECRET"),
                   enabled=(env.get("SHEETS_LOG_ENABLED", "true").lower() == "true"), **kw)

    # ---- outbox ----------------------------------------------------------------------

    def _state(self) -> dict[str, int]:
        try:
            return json.loads(self.state_path.read_text())
        except (OSError, ValueError):
            return {"next_seq": 1, "confirmed": 0}

    def enqueue(self, ev: Event) -> None:
        """EventLog subscriber. Always writes to the outbox, even when Sheets is off or down."""
        with self._lock, file_lock(self.outbox):
            st = self._state()
            row = event_to_row(ev, st["next_seq"])
            with open(self.outbox, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            st["next_seq"] += 1
            atomic_write_text(self.state_path, json.dumps(st))

    def pending(self, limit: int | None = None) -> list[dict[str, Any]]:
        if not self.outbox.exists():
            return []
        rows = []
        with open(self.outbox, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue  # a torn last line after a crash: skipped, never resent half
                if limit and len(rows) >= limit:
                    break
        return rows

    def behind(self) -> int:
        if not self.outbox.exists():
            return 0
        with open(self.outbox, encoding="utf-8") as f:
            return sum(1 for line in f if line.strip())

    def _drop_through(self, last_seq: int) -> None:
        with self._lock, file_lock(self.outbox):
            keep = [r for r in self.pending() if r["seq"] > last_seq]
            atomic_write_text(self.outbox, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in keep))
            st = self._state()
            st["confirmed"] = max(st.get("confirmed", 0), last_seq)
            atomic_write_text(self.state_path, json.dumps(st))

    # ---- sending ---------------------------------------------------------------------

    def flush_once(self) -> int:
        """Send one batch now. Returns rows confirmed; raises nothing (errors back off)."""
        if not self.enabled:
            return 0
        batch = self.pending(self.max_batch)
        if not batch:
            return 0
        self._last_send = self.clock()
        try:
            r = self._http.post(self.url, json={"secret": self.secret, "columns": COLUMNS, "rows": batch})
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            body = r.json()
            if not body.get("ok"):
                raise RuntimeError(f"script error: {str(body.get('error', ''))[:200]}")
            last_seq = int(body.get("last_seq", 0))
        except (httpx.HTTPError, ValueError, RuntimeError) as e:
            self._fails += 1
            delay = min(self.backoff_max_s, self.backoff_base_s * (2 ** (self._fails - 1)))
            self._next_try = self.clock() + delay
            self.last_error = f"{type(e).__name__}: {e}"[:300]
            log.warning("sheets mirror: %s; retry in %.0f s", self.last_error, delay)
            return 0
        self._fails = 0
        self._next_try = float("-inf")
        self.last_error = None
        before = self.behind()
        if last_seq:
            self._drop_through(last_seq)
        return before - self.behind()

    def due(self) -> bool:
        now = self.clock()
        return (self.enabled and now >= self._next_try and now - self._last_send >= self.interval_s
                and self.behind() > 0)

    def tick(self) -> int:
        return self.flush_once() if self.due() else 0

    async def run(self, check_every_s: float = 1.0) -> None:
        """Background task (FastAPI lifespan). The first batch goes out within a second."""
        while True:
            try:
                await asyncio.to_thread(self.tick)
            except Exception:  # noqa: BLE001 - the mirror never takes the server down
                log.exception("sheets mirror tick failed")
            await asyncio.sleep(check_every_s)

    def close(self) -> None:
        self._http.close()

