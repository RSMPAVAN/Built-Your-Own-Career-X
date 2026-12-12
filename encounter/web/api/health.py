"""`GET /api/health` (spec §14.4, §14.6 System): `enc doctor` checks plus live numbers.

Runs in a worker thread. Slow or paid-adjacent probes (doctor network checks, RunPod pod
list, ElevenLabs credits) are cached so polling the System page stays cheap.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from navura_core.contract import Health, HealthCheck, Slot
from navura_core.disk import disk_status
from navura_core.events import _row_to_event


def _doctor(core: Any) -> list[HealthCheck]:
    def run() -> list[HealthCheck]:
        if core.doctor is not None:
            results = core.doctor()
        else:
            from navura_core.doctor import run_checks

            results = run_checks(core.settings.doctor_milestone, core.settings.doctor_offline)
        return [HealthCheck(name=r.name, status=r.status, detail=r.detail) for r in results]

    try:
        return core.cached("doctor", core.settings.health_cache_s, run)
    except Exception as e:  # noqa: BLE001
        return [HealthCheck(name="enc doctor", status="amber", detail=f"check error: {type(e).__name__}")]


def build_health(core: Any) -> Health:
    checks: list[HealthCheck] = []
    try:
        core.conn.execute("SELECT 1").fetchone()
        checks.append(HealthCheck(name="Database", status="green", detail="SQLite OK (WAL)"))
    except Exception as e:  # noqa: BLE001
        checks.append(HealthCheck(name="Database", status="red", detail=type(e).__name__))
    checks += [c for c in _doctor(core) if c.name != "Disk free > 100 GB"]

    spend_today = core.ledger.spend_today()
    cap = core.ledger.cap_usd
    if spend_today >= cap:
        checks.append(HealthCheck(name="Spend cap", status="red",
                                  detail=f"${spend_today:.2f} of ${cap:.2f}: GPU work stopped until tomorrow"))
    else:
        checks.append(HealthCheck(name="Spend cap", status="amber" if spend_today >= 0.8 * cap else "green",
                                  detail=f"${spend_today:.2f} of ${cap:.2f} today"))

    dstatus, ddetail, free = disk_status(Path(core.settings.root))
    checks.append(HealthCheck(name="Disk free", status=dstatus, detail=ddetail))

    try:
        pods = core.cached("pods", 60, core.bridge.pods)
    except Exception as e:  # noqa: BLE001
        pods = []
        checks.append(HealthCheck(name="GPU pods", status="amber", detail=f"can't list pods: {type(e).__name__}"))
    else:
        checks.append(HealthCheck(name="GPU pods", status="red" if pods else "green",
                                  detail=f"{len(pods)} running" if pods else "none running"))

    credits = None
    if core.eleven.api_key:
        ok, detail, credits = core.cached("eleven", core.settings.health_cache_s, core.eleven.health)
        checks.append(HealthCheck(name="ElevenLabs", status="green" if ok else "amber", detail=detail))

    behind = core.sheets.behind()
    if not core.sheets.enabled:
        checks.append(HealthCheck(name="Sheets mirror", status="amber",
                                  detail=f"off or not set up; {behind} rows kept in the outbox"))
    else:
        st = "green" if behind < 50 and not core.sheets.last_error else "amber"
        checks.append(HealthCheck(name="Sheets mirror", status=st,
                                  detail=f"behind by {behind} events" + (f" ({core.sheets.last_error})"
                                                                         if core.sheets.last_error else "")))

    slots = core.scheduler.slot_status()
    if getattr(core, "graph_rt", None) is not None and "claude" in slots:
        # Claude work is done by Claude Code terminals (`enc claude worker --slot N`) from the Claude
        # task queue, so the claude pool shows that queue: claimed = slots in use, pending = waiting.
        counts = dict(core.conn.execute(
            "SELECT status, COUNT(*) FROM claude_tasks WHERE status IN ('pending','claimed') GROUP BY status").fetchall())
        slots["claude"] = Slot(used=counts.get("claimed", 0), total=slots["claude"].total,
                               queue=counts.get("pending", 0))
    errors = [_row_to_event(r) for r in core.conn.execute(
        "SELECT * FROM events WHERE status='error' ORDER BY rowid DESC LIMIT 10")]
    return Health(
        ok=not any(c.status == "red" for c in checks), checks=checks, spend_today_usd=round(spend_today, 4),
        spend_week_usd=round(core.ledger.spend_week(), 4), spend_cap_usd=cap,
        gpu_seconds_today=core.ledger.gpu_seconds_today(), running_pods=pods, elevenlabs_credits_left=credits,
        disk_free_gb=free, slots=slots, sheets_behind=behind, last_errors=errors,
        metrics={})
