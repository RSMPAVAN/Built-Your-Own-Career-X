"""Drive a stub episode with a simulated owner and simulated Claude (M3 dry run, tests).
Never used for a real episode."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from navura_core.contract import ClaudeTask, Gate, GateDecide, GatePick
from navura_core.graph_runtime import GraphRuntime
from verticals.encounter.stub_claude import answer

OwnerPolicy = Callable[[Gate], tuple[GatePick, GateDecide | None]]


def default_owner(g: Gate) -> tuple[GatePick, GateDecide | None]:
    """Quick-accept where allowed, else blind-pick A; then decide on the user's pick."""
    if g.quick_accept_allowed:
        return GatePick(quick_accept=True), None
    return GatePick(option_id=g.options[0].option_id), None


class Simulator:
    def __init__(self, rt: GraphRuntime, *, owner: OwnerPolicy = default_owner,
                 answers: dict[str, Callable[[ClaudeTask], dict | None]] | None = None,
                 gate_picks: dict[str, str] | None = None, upload_file: Path | None = None):
        self.rt, self.owner, self.answers, self.gate_picks = rt, owner, answers or {}, gate_picks
        self.upload_file = upload_file
        self.handled: list[dict[str, Any]] = []

    def answer(self, task: ClaudeTask) -> dict:
        fn = self.answers.get(task.kind)
        out = fn(task) if fn else None
        return out if out is not None else answer(task, self.rt.root, gate_picks=self.gate_picks)

    def step(self, episode_id: str) -> bool:
        """Handle the episode's current pause once. False when the episode is done."""
        st = self.rt.status(episode_id)
        if not st["started"]:
            self.rt.run(episode_id)
            return True
        if st["done"]:
            return False
        p = st["interrupt"]
        if p is None:  # crashed mid-node earlier: continue from the checkpoint
            self.rt.run(episode_id)
            return True
        self.handled.append(p)
        if p["waiting_on"] == "claude":
            t = self.rt.queue.claim(p["task_id"])
            self.rt.complete_claude_task(t.id, self.answer(t))
        elif "gate_id" in p:
            g = self.rt.gates.get(episode_id, p["gate_id"])
            if g.status == "open":
                pick, decide = self.owner(g)
                g = self.rt.pick_gate(episode_id, g.gate_id, pick)
            else:
                decide = None
            self.rt.decide_gate(episode_id, g.gate_id, decide or GateDecide(final=g.user_pick))
        else:
            f = self.upload_file or self.rt.root / "upload_stub.png"
            if not f.exists():
                f.write_bytes(b"\x89PNG stub")
            self.rt.upload_manual(p["manual_task_id"], [f])
        return True

    def drive(self, episode_id: str, *, until: Callable[[dict], bool] | None = None, max_steps: int = 500) -> dict:
        for _ in range(max_steps):
            st = self.rt.status(episode_id)
            if st["started"] and until and until(st):
                return st
            if not self.step(episode_id):
                return self.rt.status(episode_id)
        raise RuntimeError(f"{episode_id} did not finish in {max_steps} steps")
