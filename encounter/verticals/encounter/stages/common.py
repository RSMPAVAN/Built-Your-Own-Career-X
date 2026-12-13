"""Shared plumbing for the real stage bodies (M9).

`Deps` gives each stage its outside world, injectable through `GraphRuntime(options=...)`
so tests run with fakes and never touch the network or money:

    options = {"stage_mode": "real", "env": {...}, "eleven": FakeEleven, "segmenter": fn,
               "mouth_open": fn, "ledger": CostLedger(...)}

Stage modules receive the graph's `Nodes` object (`n`) for its helpers (`step`, `write`,
`epath`, `key`, `brief`, `load`) and the episode state; they return the state update dict.
Interrupts (Claude tasks, Manual tasks, GPU jobs) always happen OUTSIDE `n.step(...)`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Callable

from langgraph.types import interrupt

from navura_core.contract import GateOption, ManualTask
from navura_core.cost_ledger import DEFAULT_CAP_USD, CostLedger
from navura_core.graph_runtime import GraphRuntime, wait_manual
from navura_core.security import env_float, load_env
from verticals.encounter import schemas as s
from verticals.encounter.stages.mode import StagePrereqMissing

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".flac"}


class Deps:
    """Lazy, cached outside-world handles for one GraphRuntime."""

    def __init__(self, rt: GraphRuntime):
        self.rt = rt
        self._cache: dict[str, Any] = {}

    def _get(self, name: str, make: Callable[[], Any]) -> Any:
        if name in self.rt.options:
            return self.rt.options[name]
        if name not in self._cache:
            self._cache[name] = make()
        return self._cache[name]

    @property
    def env(self) -> dict[str, str]:
        return self._get("env", load_env)

    @property
    def ledger(self) -> CostLedger:
        return self._get("ledger", lambda: CostLedger(
            self.rt.log, cap_usd=env_float(self.env, "SPEND_CAP_USD_PER_DAY", DEFAULT_CAP_USD)))

    @property
    def eleven(self):
        def make():
            from navura_core.elevenlabs_client import ElevenLabsClient
            return ElevenLabsClient.from_env(self.env, ledger=self.ledger)
        return self._get("eleven", make)

    @property
    def segmenter(self) -> Callable:
        from verticals.encounter.stages.frames import rembg_segmenter
        return self._get("segmenter", lambda: rembg_segmenter)

    @property
    def mouth_open(self) -> Callable | None:
        from verticals.encounter.stages import faces
        return self._get("mouth_open", lambda: faces.default_mouth_open(self.env, self.rt.root))


def deps(rt: GraphRuntime) -> Deps:
    d = getattr(rt, "_stage_deps", None)
    if d is None:
        d = Deps(rt)
        rt._stage_deps = d  # type: ignore[attr-defined]
    return d


# ---- small helpers -----------------------------------------------------------------------

def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def edir(rt: GraphRuntime, episode_id: str) -> Path:
    return rt.root / "episodes" / episode_id


def read_json(p: Path, default: Any = None) -> Any:
    return json.loads(p.read_text()) if p.exists() else default


def write_json(p: Path, data: Any) -> Path:
    from navura_core.artifacts import atomic_write_json
    p.parent.mkdir(parents=True, exist_ok=True)
    return atomic_write_json(p, data)


def copy_into(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or sha256_file(dst) != sha256_file(src):
        tmp = dst.with_name(f".{dst.name}.tmp")
        shutil.copyfile(src, tmp)
        tmp.replace(dst)
    return dst


def prereq(ev, what: str, action: str) -> StagePrereqMissing:
    """Log the owner action on the timeline (inside a step) and return the error to raise."""
    ev.emit("stage.progress", f"Blocked: {what}. {action}", status="error",
            payload={"blocked": what, "owner_action": action})
    return StagePrereqMissing(what, action)


def wait_manual_approved(rt: GraphRuntime, *, episode_id: str, stage: str, title: str, prompt: str, key: str,
                         reference_paths: list[str] | None = None, kind: str = "other",
                         need_approval: bool = False) -> ManualTask:
    """`wait_manual`, optionally also waiting for the owner's "Done" (approve) after the upload."""
    mt = wait_manual(rt, episode_id=episode_id, stage=stage, title=title, prompt=prompt, key=key,
                     reference_paths=reference_paths, kind=kind)
    while need_approval and mt.status != "approved":
        interrupt({"waiting_on": "owner", "episode_id": episode_id, "manual_task_id": mt.id, "stage": stage,
                   "need": "approved"})  # GraphDriver.ready waits for Done, not just the upload
        mt = rt.manual.get(mt.id)
    return mt


def request_images(rt: GraphRuntime, *, episode_id: str, stage: str, items: list[dict]) -> dict[str, str]:
    """One Manual task card per picture (owner rule 2026-12-13). Every card is created first, so the
    owner sees all of them at once; then the stage waits for each upload. The system picks among
    the uploaded versions (the owner may overrule on the card). Returns {slot: picked path}.

    item: {slot, key, title, prompt, refs[], face_refs[], kind="nano_banana", expect_16x9=True}"""
    for it in items:
        rt.manual.request(episode_id=episode_id, stage=stage, kind=it.get("kind", "nano_banana"), title=it["title"],
                          prompt=it["prompt"], reference_paths=it.get("refs") or [], key=it["key"], slot=it["slot"],
                          face_refs=it.get("face_refs") or [], expect_16x9=it.get("expect_16x9", True))
    out = {}
    for it in items:
        mt = wait_manual(rt, episode_id=episode_id, stage=stage, title=it["title"], prompt=it["prompt"],
                         key=it["key"], reference_paths=it.get("refs") or [], kind=it.get("kind", "nano_banana"))
        mt = rt.manual.get(mt.id)
        chosen = mt.picked or next((u for u in mt.uploads if Path(u).suffix.lower() in IMAGE_EXT), None)
        if chosen:
            out[it["slot"]] = chosen
    return out


def write_gate_options(n, ev, state: s.EpisodeState, gate_id: str, options: list[GateOption]) -> str:
    """Real gate options (§9) proposed by the stage; the gate node shows these instead of stub A/B."""
    s.GateOptionsFile.model_validate([o.model_dump() for o in options])  # 2-3 options
    for o in options:
        for p in o.artifact_paths:
            if not n.rt.abs(p).exists():
                raise FileNotFoundError(f"gate option {o.option_id} points at a missing artifact {p}")
    return n.write(ev, n.epath(state, f"gates/{gate_id}.proposed.json"), [o.model_dump() for o in options],
                   gate_id, "GateOptionsFile")


def options_key(gate_id: str) -> str:
    return f"options_{gate_id}"
