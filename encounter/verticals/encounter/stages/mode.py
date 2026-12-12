"""Stage mode switch (M9): `stub` (placeholder artifacts, no spend) or `real` (the §8 stage bodies).

Resolution order, once per episode:
1. `GraphRuntime(options={"stage_mode": ...})` (tests, simulate.py): not pinned.
2. Under pytest: `stub` (not pinned, no event; checked before .env so tests never spend).
3. `ENC_STAGE_MODE=stub|real` in the environment / .env: pinned.
4. Otherwise `real` when the paid prerequisites exist (ElevenLabs key, NITHYA_VOICE_ID, a GPU
   provider), else `stub`, with a warn event that names what is missing: pinned.

"Pinned" = written to `episodes/<id>/stage_mode.json`, so one episode is either all real or all
stub and never switches half way (a real episode never silently falls back to stub output). In
real mode a missing prerequisite stops the stage with `StagePrereqMissing` (an error event with
the owner action) or a Manual task; it never produces stub files.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal

from navura_core.events import now_iso

Mode = Literal["stub", "real"]
MODE_FILE = "stage_mode.json"


class StagePrereqMissing(RuntimeError):
    """A real stage cannot run: something only the owner can provide is missing.
    The message is owner-facing (what is missing and what to do)."""

    def __init__(self, what: str, action: str):
        super().__init__(f"{what}. Owner: {action}")
        self.what, self.action = what, action


@dataclass
class ModeInfo:
    mode: Mode
    reason: str
    missing: list[str]


def gpu_configured(env: dict[str, str]) -> bool:
    kaggle = bool(env.get("KAGGLE_API_TOKEN") or env.get("KAGGLE_USERNAME")
                  or (Path.home() / ".kaggle" / "kaggle.json").exists())
    return bool(env.get("RUNPOD_API_KEY")) or kaggle


def paid_prereqs_missing(env: dict[str, str]) -> list[str]:
    """Names only (never values) of what a real episode needs before it can run unattended."""
    missing = [k for k in ("ELEVENLABS_API_KEY", "NITHYA_VOICE_ID") if not env.get(k)]
    if not gpu_configured(env):
        missing.append("RUNPOD_API_KEY (or Kaggle credentials)")
    return missing


def under_pytest() -> bool:
    return "PYTEST_CURRENT_TEST" in os.environ


def resolve(rt: Any, episode_id: str, env: "dict[str, str] | Callable[[], dict[str, str]]") -> ModeInfo:
    opt = (rt.options or {}).get("stage_mode")
    if opt in ("stub", "real"):
        return ModeInfo(opt, "set by the runtime options", [])
    if under_pytest():  # before .env: an owner's ENC_STAGE_MODE=real must never make tests spend
        return ModeInfo("stub", "running under pytest", [])
    p = rt.root / "episodes" / episode_id / MODE_FILE
    if p.exists():
        d = json.loads(p.read_text())
        return ModeInfo(d["mode"], d.get("reason", "pinned"), d.get("missing", []))
    env = env() if callable(env) else env
    explicit = (env.get("ENC_STAGE_MODE") or "").strip().lower()
    if explicit in ("stub", "real"):
        info = ModeInfo(explicit, "ENC_STAGE_MODE", [])  # type: ignore[arg-type]
    else:
        missing = paid_prereqs_missing(env)
        info = ModeInfo("stub" if missing else "real",
                        "auto: missing " + ", ".join(missing) if missing else "auto: every prerequisite set",
                        missing)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"mode": info.mode, "reason": info.reason, "missing": info.missing,
                             "pinned_at": now_iso()}, indent=2))
    rt.log.emit("stage.progress", actor="system", episode_id=episode_id, stage="intake",
                status="warn" if info.mode == "stub" else "ok",
                summary=(f"Episode runs in {info.mode.upper()} mode ({info.reason})"
                         + ("; set ENC_STAGE_MODE=real once the keys are in .env" if info.mode == "stub" else "")),
                payload={"stage_mode": info.mode, "missing": info.missing},
                artifacts=[str(p.relative_to(rt.root))])
    return info
