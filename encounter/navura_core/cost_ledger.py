"""Cost ledger (spec C1, §10, §16.2, §23.2).

Every paid call writes a `cost.gpu` or `cost.voice` event through the EventLog; the
ledger reads them back from the `events` table (SQLite stays the source of truth).
Days are IST calendar days (the owner's day, same as the Sheets tabs).

    ledger = CostLedger(log, cap_usd=3.0)
    ledger.record_gpu(episode_id, provider="runpod", gpu_seconds=420, usd_per_hour=0.69)
    ledger.ensure_gpu_allowed(estimate_usd=0.4)   # raises SpendCapReached
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from navura_core.events import EventLog
from navura_core.security import env_float, load_env

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_CAP_USD = 3.0


class SpendCapReached(RuntimeError):
    """GPU work is blocked: today's spend (plus the estimate) would exceed the cap."""


def ist_day(ts: datetime | None = None) -> str:
    return (ts or datetime.now(timezone.utc)).astimezone(IST).strftime("%Y-%m-%d")


def ist_day_bounds_utc(day: str) -> tuple[str, str]:
    """[start, end) of an IST day as UTC ISO strings comparable with `events.ts`."""
    start = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=IST)
    end = start + timedelta(days=1)
    f = lambda d: d.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")  # noqa: E731
    return f(start), f(end)


def next_ist_midnight_utc(now: datetime | None = None) -> datetime:
    now = (now or datetime.now(timezone.utc)).astimezone(IST)
    nxt = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt.astimezone(timezone.utc)


class CostLedger:
    def __init__(self, log: EventLog, cap_usd: float | None = None,
                 now: "callable | None" = None):
        self.log = log
        self.conn = log.conn
        if cap_usd is None:
            cap_usd = env_float(load_env(), "SPEND_CAP_USD_PER_DAY", DEFAULT_CAP_USD)
        self.cap_usd = cap_usd
        self._now = now or (lambda: datetime.now(timezone.utc))

    # ---- writing ---------------------------------------------------------------

    def record_gpu(self, episode_id: str | None, *, provider: str, gpu_seconds: float,
                   usd_per_hour: float, gpu: str = "", job_id: str | None = None,
                   correlation_id: str | None = None):
        usd = round(gpu_seconds * usd_per_hour / 3600.0, 6)
        return self.log.emit(
            "cost.gpu", actor="gpu", episode_id=episode_id, stage="shot_gen",
            summary=f"{provider} {gpu or 'GPU'}: {gpu_seconds:.0f} s, ${usd:.3f}",
            payload={"provider": provider, "units": gpu_seconds, "unit": "gpu_seconds",
                     "gpu_seconds": gpu_seconds, "usd_per_hour": usd_per_hour, "usd": usd,
                     "gpu": gpu, "job_id": job_id},
            correlation_id=correlation_id,
        )

    def record_voice(self, episode_id: str | None, *, characters: int, usd: float,
                     provider: str = "elevenlabs", voice_id: str | None = None,
                     stage: str | None = "voices", correlation_id: str | None = None):
        return self.log.emit(
            "cost.voice", actor="system", episode_id=episode_id, stage=stage,
            summary=f"{provider}: {characters} characters, ${usd:.3f}",
            payload={"provider": provider, "units": characters, "unit": "characters",
                     "usd": round(usd, 6), "voice_id": voice_id},
            correlation_id=correlation_id,
        )

    # ---- reading ---------------------------------------------------------------

    def _sum(self, where: str, args: list, field: str = "usd") -> float:
        total = 0.0
        for (payload,) in self.conn.execute(
                f"SELECT payload FROM events WHERE type LIKE 'cost.%' {where}", args):
            try:
                total += float(json.loads(payload).get(field) or 0)
            except (ValueError, TypeError):
                pass
        return round(total, 6)

    def spend_on_day(self, day: str) -> float:
        a, b = ist_day_bounds_utc(day)
        return self._sum("AND ts >= ? AND ts < ?", [a, b])

    def spend_today(self) -> float:
        return self.spend_on_day(ist_day(self._now()))

    def spend_week(self) -> float:
        """Last 7 IST days including today."""
        today = datetime.strptime(ist_day(self._now()), "%Y-%m-%d")
        start, _ = ist_day_bounds_utc((today - timedelta(days=6)).strftime("%Y-%m-%d"))
        _, end = ist_day_bounds_utc(today.strftime("%Y-%m-%d"))
        return self._sum("AND ts >= ? AND ts < ?", [start, end])

    def gpu_seconds_today(self) -> int:
        a, b = ist_day_bounds_utc(ist_day(self._now()))
        return int(self._sum("AND type = 'cost.gpu' AND ts >= ? AND ts < ?", [a, b], "gpu_seconds"))

    def episode_spend(self, episode_id: str) -> float:
        return self._sum("AND episode_id = ?", [episode_id])

    def spend_by_episode(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for eid, payload in self.conn.execute(
                "SELECT episode_id, payload FROM events WHERE type LIKE 'cost.%' AND episode_id IS NOT NULL"):
            try:
                out[eid] = round(out.get(eid, 0.0) + float(json.loads(payload).get("usd") or 0), 6)
            except (ValueError, TypeError):
                pass
        return out

    # ---- the cap ---------------------------------------------------------------

    def remaining_today(self) -> float:
        return max(0.0, round(self.cap_usd - self.spend_today(), 6))

    def cap_reached(self, running_usd: float = 0.0) -> bool:
        """running_usd: what a pod still running has cost so far (not in the ledger until it stops)."""
        return self.spend_today() + max(0.0, running_usd) >= self.cap_usd

    def gpu_allowed(self, estimate_usd: float = 0.0) -> bool:
        return self.spend_today() + max(0.0, estimate_usd) <= self.cap_usd and not self.cap_reached()

    def ensure_gpu_allowed(self, estimate_usd: float = 0.0) -> None:
        if not self.gpu_allowed(estimate_usd):
            raise SpendCapReached(
                f"daily cap ${self.cap_usd:.2f}: spent ${self.spend_today():.2f} today, "
                f"batch estimate ${estimate_usd:.2f}; queued for tomorrow")
