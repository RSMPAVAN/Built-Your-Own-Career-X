"""Gate protocol (spec §9, §7.5). Vertical-agnostic; gate ids come from `contract.GATES`.

Order, enforced here:
  1. `write_options` -> gates/<gate>.options.json (2-3 options)
  2. `write_claude_pick` -> gates/<gate>.claude.json, BEFORE the user is asked
  3. `open` (refuses without claude.json) -> gate.opened; the owner is now asked
  4. `pick` blind -> gate.user_picked, then gate.claude_revealed
  5. agreed -> `decide`; different -> `why` (creates a gate_reply Claude task) -> `add_reply`,
     at most 2 rounds; the user's final pick wins a tie
  6. `decide` -> gates/<gate>.decision.json + one line in the episode's gate log and DECISIONS
Quick accept ("Accept Claude's pick", no blind pick) only where `GATES[gate][1]` is True.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from navura_core.contract import GATES, Gate, GateDecide, GateOption, GatePick, GateRound
from navura_core.db import register_schema
from navura_core.events import EventLog, now_iso

MAX_ROUNDS = 2
REDO = "redo"

register_schema(
    "gates",
    """
    CREATE TABLE IF NOT EXISTS gates (
      episode_id TEXT NOT NULL, gate_id TEXT NOT NULL, attempt INTEGER NOT NULL,
      status TEXT NOT NULL, user_pick TEXT, quick_accept INTEGER NOT NULL DEFAULT 0,
      rounds TEXT NOT NULL DEFAULT '[]', final TEXT, note TEXT, reply_task_id TEXT,
      opened_at TEXT NOT NULL, decided_at TEXT,
      PRIMARY KEY (episode_id, gate_id)
    );
    """,
)


class ClaudePickFile(BaseModel):
    option_id: str
    reason: str = Field(min_length=1)
    written_at: str
    attempt: int = 1


class DecisionRound(BaseModel):
    who: Literal["user", "claude"]
    text: str


class DecisionFile(BaseModel):
    user_pick: str | None
    claude_pick: str
    agreed: bool
    rounds: list[DecisionRound] = Field(default_factory=list)
    final: str
    decided_at: str
    quick_accept: bool = False
    note: str | None = None
    attempt: int = 1


class GateError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def short_name(gate_id: str) -> str:
    return GATES[gate_id][0].split(" ")[0]  # "G3 Script" -> "G3", "Release" -> "Release"


class GateStore:
    def __init__(self, conn: sqlite3.Connection, log: EventLog, root: Path, *,
                 decisions_path: Path | None = None, queue=None):
        self.conn, self.log, self.root = conn, log, Path(root)
        self.decisions_path = Path(decisions_path) if decisions_path else None
        self.queue = queue  # ClaudeQueue, for gate_reply tasks

    # ---- files ------------------------------------------------------------------
    def gate_dir(self, episode_id: str) -> Path:
        d = self.root / "episodes" / episode_id / "gates"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _file(self, episode_id: str, gate_id: str, kind: str) -> Path:
        self._check_gate(gate_id)
        return self.gate_dir(episode_id) / f"{gate_id}.{kind}.json"

    def rel(self, p: Path) -> str:
        return str(p.relative_to(self.root))

    @staticmethod
    def _check_gate(gate_id: str) -> None:
        if gate_id not in GATES:
            raise GateError("unknown_gate", f"unknown gate {gate_id}")

    def write_options(self, episode_id: str, gate_id: str, options: list[GateOption]) -> Path:
        if not 2 <= len(options) <= 3:
            raise GateError("bad_options", "a gate needs 2-3 options (§9)")
        ids = [o.option_id for o in options]
        if len(set(ids)) != len(ids) or REDO in ids:
            raise GateError("bad_options", "option ids must be unique and not 'redo'")
        p = self._file(episode_id, gate_id, "options")
        p.write_text(json.dumps([o.model_dump() for o in options], indent=2))
        return p

    def options(self, episode_id: str, gate_id: str) -> list[GateOption]:
        p = self._file(episode_id, gate_id, "options")
        if not p.exists():
            raise GateError("no_options", f"{self.rel(p)} missing")
        return [GateOption(**o) for o in json.loads(p.read_text())]

    def write_claude_pick(self, episode_id: str, gate_id: str, option_id: str, reason: str,
                          *, attempt: int = 1) -> Path:
        if option_id not in {o.option_id for o in self.options(episode_id, gate_id)}:
            raise GateError("bad_option", f"{option_id} is not an option of {gate_id}")
        row = self._row(episode_id, gate_id)
        if row and row["attempt"] == attempt and row["user_pick"] is not None:
            raise GateError("too_late", "the user has already picked; Claude's pick must come first")
        p = self._file(episode_id, gate_id, "claude")
        p.write_text(ClaudePickFile(option_id=option_id, reason=reason, written_at=now_iso(),
                                    attempt=attempt).model_dump_json(indent=2))
        return p

    def claude_pick(self, episode_id: str, gate_id: str, *, attempt: int | None = None) -> ClaudePickFile | None:
        p = self._file(episode_id, gate_id, "claude")
        if not p.exists():
            return None
        pick = ClaudePickFile.model_validate_json(p.read_text())
        if attempt is not None and pick.attempt != attempt:
            return None  # a pick from an earlier round (before a redo) does not count
        return pick

    def decision(self, episode_id: str, gate_id: str) -> DecisionFile | None:
        p = self._file(episode_id, gate_id, "decision")
        return DecisionFile.model_validate_json(p.read_text()) if p.exists() else None

    # ---- rows ---------------------------------------------------------------------
    def _row(self, episode_id: str, gate_id: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM gates WHERE episode_id=? AND gate_id=?",
                                 (episode_id, gate_id)).fetchone()

    def _require(self, episode_id: str, gate_id: str) -> sqlite3.Row:
        self._check_gate(gate_id)
        r = self._row(episode_id, gate_id)
        if not r:
            raise GateError("not_open", f"gate {gate_id} of {episode_id} is not open")
        return r

    def _set(self, episode_id: str, gate_id: str, **cols) -> None:
        sets = ", ".join(f"{k}=?" for k in cols)
        self.conn.execute(f"UPDATE gates SET {sets} WHERE episode_id=? AND gate_id=?",
                          (*cols.values(), episode_id, gate_id))

    # ---- protocol -----------------------------------------------------------------
    def open(self, episode_id: str, gate_id: str, *, attempt: int = 1) -> Gate:
        """Ask the owner. Refuses unless Claude's pick for this attempt is already on disk."""
        self.options(episode_id, gate_id)
        if self.claude_pick(episode_id, gate_id, attempt=attempt) is None:
            raise GateError("claude_pick_missing",
                            f"{gate_id}.claude.json (attempt {attempt}) must exist before the user is asked (§9)")
        row = self._row(episode_id, gate_id)
        if row and row["attempt"] >= attempt:
            return self.get(episode_id, gate_id)  # already open for this attempt (idempotent)
        if row:
            self.conn.execute("DELETE FROM gates WHERE episode_id=? AND gate_id=?", (episode_id, gate_id))
        self.conn.execute("INSERT INTO gates (episode_id, gate_id, attempt, status, opened_at) VALUES (?,?,?,?,?)",
                          (episode_id, gate_id, attempt, "open", now_iso()))
        opts = self.options(episode_id, gate_id)
        self.log.emit("gate.opened", actor="system", episode_id=episode_id, stage=gate_id,
                      summary=f"{GATES[gate_id][0]} is waiting for your pick ({len(opts)} options)",
                      payload={"gate_id": gate_id, "attempt": attempt, "options": [o.option_id for o in opts]},
                      artifacts=[a for o in opts for a in o.artifact_paths])
        return self.get(episode_id, gate_id)

    def get(self, episode_id: str, gate_id: str) -> Gate:
        r = self._require(episode_id, gate_id)
        revealed = r["user_pick"] is not None or bool(r["quick_accept"])
        pick = self.claude_pick(episode_id, gate_id, attempt=r["attempt"]) if revealed else None
        agreed = None
        if revealed and pick:
            agreed = r["user_pick"] == pick.option_id
        return Gate(
            episode_id=episode_id, gate_id=gate_id, name=GATES[gate_id][0], status=r["status"],
            quick_accept_allowed=GATES[gate_id][1], options=self.options(episode_id, gate_id),
            user_pick=r["user_pick"], claude_pick=pick.option_id if pick else None,
            claude_reason=pick.reason if pick else None, agreed=agreed,
            rounds=[GateRound(**x) for x in json.loads(r["rounds"])], final=r["final"],
            quick_accept=bool(r["quick_accept"]), opened_at=r["opened_at"], decided_at=r["decided_at"],
        )

    def list(self, status: str | None = None, episode_id: str | None = None) -> list[Gate]:
        """status='open' means every gate not decided yet (the Gate inbox, §23.3)."""
        q, args = "SELECT episode_id, gate_id FROM gates WHERE 1=1", []
        if status == "open":
            q += " AND status != 'decided'"
        elif status:
            q += " AND status = ?"; args.append(status)
        if episode_id:
            q += " AND episode_id = ?"; args.append(episode_id)
        return [self.get(r["episode_id"], r["gate_id"]) for r in self.conn.execute(q + " ORDER BY opened_at", args)]

    def pick(self, episode_id: str, gate_id: str, body: GatePick) -> Gate:
        r = self._require(episode_id, gate_id)
        if r["status"] != "open":
            raise GateError("already_picked", f"{gate_id} is {r['status']}; the blind pick happens once")
        pick = self.claude_pick(episode_id, gate_id, attempt=r["attempt"])
        if pick is None:
            raise GateError("claude_pick_missing", "Claude's pick must be written before the user picks (§9)")
        if body.quick_accept:
            if not GATES[gate_id][1]:
                raise GateError("quick_accept_not_allowed",
                                f"{GATES[gate_id][0]} always uses the full blind two-pick (§9)")
            user_pick = pick.option_id
        else:
            if body.option_id not in {o.option_id for o in self.options(episode_id, gate_id)}:
                raise GateError("bad_option", f"{body.option_id!r} is not an option of {gate_id}")
            user_pick = body.option_id
        agreed = user_pick == pick.option_id
        self._set(episode_id, gate_id, user_pick=user_pick, quick_accept=int(body.quick_accept),
                  status="picked" if agreed else "debating")
        self.log.emit("gate.user_picked", actor="user", episode_id=episode_id, stage=gate_id,
                      summary=("You accepted Claude's pick" if body.quick_accept else f"You picked {user_pick}")
                      + f" at {GATES[gate_id][0]}",
                      payload={"gate_id": gate_id, "user_pick": user_pick, "quick_accept": body.quick_accept})
        self.log.emit("gate.claude_revealed", actor="claude", episode_id=episode_id, stage=gate_id,
                      summary=f"Claude picked {pick.option_id}: " + ("same as you" if agreed else "different from you"),
                      payload={"gate_id": gate_id, "claude_pick": pick.option_id, "reason": pick.reason,
                               "agreed": agreed})
        return self.get(episode_id, gate_id)

    def why(self, episode_id: str, gate_id: str, text: str) -> Gate:
        r = self._require(episode_id, gate_id)
        if r["status"] != "debating":
            raise GateError("not_debating", f"{gate_id} is {r['status']}; 'why' only follows a different pick")
        rounds = json.loads(r["rounds"])
        if rounds and rounds[-1]["who"] == "user":
            raise GateError("reply_pending", "Claude has not replied to your last reason yet")
        if sum(x["who"] == "user" for x in rounds) >= MAX_ROUNDS:
            raise GateError("max_rounds", f"at most {MAX_ROUNDS} rounds; decide now (your pick wins a tie)")
        if not text.strip():
            raise GateError("empty", "say why")
        rounds.append({"who": "user", "text": text.strip(), "at": now_iso()})
        n = sum(x["who"] == "user" for x in rounds)
        task_id = None
        if self.queue is not None:
            pick = self.claude_pick(episode_id, gate_id, attempt=r["attempt"])
            task, _ = self.queue.create(
                episode_id=episode_id, stage=gate_id, kind="gate_reply", agent="showrunner",
                key=f"{episode_id}/{gate_id}/a{r['attempt']}/why{n}",
                instructions=("The owner disagrees with your gate pick. Reply once with evidence (facts, "
                              "artifact paths, rules). Concede if they are right. Output {\"text\": \"...\"}."),
                input={"gate_id": gate_id, "user_pick": r["user_pick"], "claude_pick": pick.option_id if pick else None,
                       "claude_reason": pick.reason if pick else None, "rounds": rounds,
                       "options_path": self.rel(self._file(episode_id, gate_id, "options"))})
            task_id = task.id
        self._set(episode_id, gate_id, rounds=json.dumps(rounds), reply_task_id=task_id)
        self.log.emit("gate.why", actor="user", episode_id=episode_id, stage=gate_id,
                      summary=f"You explained your pick at {GATES[gate_id][0]} (round {n})",
                      payload={"gate_id": gate_id, "round": n, "text": text.strip()[:2000], "reply_task_id": task_id})
        return self.get(episode_id, gate_id)

    def attempt(self, episode_id: str, gate_id: str) -> int:
        return self._require(episode_id, gate_id)["attempt"]

    def reply_task_id(self, episode_id: str, gate_id: str) -> str | None:
        return self._require(episode_id, gate_id)["reply_task_id"]

    def add_reply(self, episode_id: str, gate_id: str, text: str) -> Gate:
        r = self._require(episode_id, gate_id)
        rounds = json.loads(r["rounds"])
        if not rounds or rounds[-1]["who"] != "user":
            raise GateError("no_question", "nothing to reply to")
        rounds.append({"who": "claude", "text": text, "at": now_iso()})
        self._set(episode_id, gate_id, rounds=json.dumps(rounds), reply_task_id=None)
        self.log.emit("gate.reply", actor="claude", episode_id=episode_id, stage=gate_id,
                      summary=f"Claude replied at {GATES[gate_id][0]}",
                      payload={"gate_id": gate_id, "text": text[:2000]})
        return self.get(episode_id, gate_id)

    def decide(self, episode_id: str, gate_id: str, body: GateDecide) -> Gate:
        r = self._require(episode_id, gate_id)
        if r["status"] == "decided":
            raise GateError("already_decided", f"{gate_id} is already decided")
        if r["status"] == "open":
            raise GateError("not_picked", "pick first (blind), or quick accept where allowed")
        opts = {o.option_id for o in self.options(episode_id, gate_id)}
        if body.final not in opts and body.final != REDO:
            raise GateError("bad_option", f"{body.final!r} is not an option of {gate_id} (or 'redo')")
        if body.final == REDO and not (body.note or "").strip():
            raise GateError("note_required", "a redo needs a note for the stage")
        pick = self.claude_pick(episode_id, gate_id, attempt=r["attempt"])
        rounds = json.loads(r["rounds"])
        agreed = r["user_pick"] == pick.option_id
        decided_at = now_iso()
        decision = DecisionFile(user_pick=r["user_pick"], claude_pick=pick.option_id, agreed=agreed,
                                rounds=[DecisionRound(who=x["who"], text=x["text"]) for x in rounds],
                                final=body.final, decided_at=decided_at, quick_accept=bool(r["quick_accept"]),
                                note=body.note, attempt=r["attempt"])
        p = self._file(episode_id, gate_id, "decision")
        p.write_text(decision.model_dump_json(indent=2))
        reason = body.note or next((x["text"] for x in reversed(rounds) if x["who"] == "user"), None) or pick.reason
        line = (f"{decided_at[:10]} {episode_id} {short_name(gate_id)} user={r['user_pick']} "
                f"claude={pick.option_id} final={body.final} agreed={str(agreed).lower()}"
                + (" quick_accept=true" if r["quick_accept"] else "")
                + f" reason={json.dumps(' '.join(reason.split())[:200])}")
        self._append_line(self.gate_dir(episode_id) / "gate_log.md", line)
        if self.decisions_path:
            self._append_line(self.decisions_path, line)
        self._set(episode_id, gate_id, status="decided", final=body.final, note=body.note, decided_at=decided_at)
        self.log.emit("gate.decided", actor="user", episode_id=episode_id, stage=gate_id,
                      summary=f"{GATES[gate_id][0]} decided: {body.final}" + (" (redo)" if body.final == REDO else ""),
                      payload={"gate_id": gate_id, "final": body.final, "agreed": agreed,
                               "quick_accept": bool(r["quick_accept"]), "note": body.note, "line": line},
                      artifacts=[self.rel(p)])
        return self.get(episode_id, gate_id)

    @staticmethod
    def _append_line(path: Path, line: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as f:
            f.write(line + "\n")
