"""Manual tasks (spec §8 stages 7/9/11, §14.6 page 6): work only the owner can do,
for example a Gemini Nano Banana image. request -> upload -> approve.

A node `request()`s (idempotent on key) and `interrupt()`s; `GraphRuntime.upload_manual`
stores the files and resumes the graph. Events: manual.requested / uploaded / approved.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from ulid import ULID

from navura_core.contract import ManualTask
from navura_core.db import register_schema
from navura_core.events import EventLog, now_iso

ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3", ".mp4", ".json", ".txt"}

register_schema(
    "manual_tasks",
    """
    CREATE TABLE IF NOT EXISTS manual_tasks (
      id TEXT PRIMARY KEY, key TEXT UNIQUE, episode_id TEXT, stage TEXT, kind TEXT NOT NULL,
      title TEXT NOT NULL, prompt TEXT NOT NULL, reference_paths TEXT NOT NULL,
      status TEXT NOT NULL, uploads TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL
    );
    """,
)


class ManualTaskError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _row(r: sqlite3.Row) -> ManualTask:
    d = dict(r)
    d.pop("key")
    d["reference_paths"] = json.loads(d["reference_paths"])
    d["uploads"] = json.loads(d["uploads"])
    return ManualTask(**d)


class ManualTasks:
    def __init__(self, conn: sqlite3.Connection, log: EventLog, root: Path):
        self.conn, self.log, self.root = conn, log, Path(root)

    def request(self, *, title: str, prompt: str, kind: str = "nano_banana", episode_id: str | None = None,
                stage: str | None = None, reference_paths: list[str] | None = None,
                key: str | None = None) -> tuple[ManualTask, bool]:
        if key:
            r = self.conn.execute("SELECT * FROM manual_tasks WHERE key=?", (key,)).fetchone()
            if r and r["status"] == "cancelled":  # asked for again after a cancel: open it again
                self.conn.execute("UPDATE manual_tasks SET status='requested', title=?, prompt=?, reference_paths=?"
                                  " WHERE id=?", (title, prompt, json.dumps(reference_paths or []), r["id"]))
                self.log.emit("manual.requested", actor="system", episode_id=episode_id, stage=stage,
                              summary=f"Manual task for you: {title}", payload={"manual_task_id": r["id"], "kind": kind},
                              artifacts=reference_paths or [])
                return self.get(r["id"]), True
            if r:
                return _row(r), False
        tid = str(ULID())
        self.conn.execute(
            "INSERT INTO manual_tasks (id, key, episode_id, stage, kind, title, prompt, reference_paths, status, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (tid, key, episode_id, stage, kind, title, prompt, json.dumps(reference_paths or []), "requested", now_iso()))
        self.log.emit("manual.requested", actor="system", episode_id=episode_id, stage=stage,
                      summary=f"Manual task for you: {title}", payload={"manual_task_id": tid, "kind": kind},
                      artifacts=reference_paths or [])
        return self.get(tid), True

    def get(self, task_id: str) -> ManualTask:
        r = self.conn.execute("SELECT * FROM manual_tasks WHERE id=?", (task_id,)).fetchone()
        if not r:
            raise ManualTaskError("not_found", f"no manual task {task_id}")
        return _row(r)

    def list(self, status: str | None = None, episode_id: str | None = None) -> list[ManualTask]:
        q, args = "SELECT * FROM manual_tasks WHERE 1=1", []
        if status:
            q += " AND status=?"; args.append(status)
        if episode_id:
            q += " AND episode_id=?"; args.append(episode_id)
        return [_row(r) for r in self.conn.execute(q + " ORDER BY rowid", args)]

    def upload(self, task_id: str, files: list[Path | str]) -> ManualTask:
        """Copy the owner's files into episodes/<id>/manual/<task_id>/ (or manual/<task_id>/)."""
        task = self.get(task_id)
        if task.status in ("approved", "cancelled"):
            raise ManualTaskError("bad_state", f"task already {task.status}")
        if not files:
            raise ManualTaskError("no_files", "upload at least one file")
        base = self.root / "episodes" / task.episode_id / "manual" / task_id if task.episode_id \
            else self.root / "manual" / task_id
        base.mkdir(parents=True, exist_ok=True)
        stored = list(task.uploads)
        for f in map(Path, files):
            if not f.is_file():
                raise ManualTaskError("missing_file", f"{f} is not a file")
            if f.suffix.lower() not in ALLOWED_SUFFIXES:
                raise ManualTaskError("bad_type", f"{f.name}: type {f.suffix} not accepted")
            dest = base / f.name
            shutil.copyfile(f, dest)
            rel = str(dest.relative_to(self.root))
            if rel not in stored:
                stored.append(rel)
        self.conn.execute("UPDATE manual_tasks SET status='uploaded', uploads=? WHERE id=?", (json.dumps(stored), task_id))
        self.log.emit("manual.uploaded", actor="user", episode_id=task.episode_id, stage=task.stage,
                      summary=f"You uploaded {len(files)} file(s) for: {task.title}",
                      payload={"manual_task_id": task_id}, artifacts=stored)
        return self.get(task_id)

    def open_ids_with_key_prefix(self, prefix: str) -> list[str]:
        rows = self.conn.execute("SELECT id FROM manual_tasks WHERE key LIKE ? ESCAPE '\\' AND status IN"
                                 " ('requested','uploaded') ORDER BY rowid",
                                 (prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%",)).fetchall()
        return [r["id"] for r in rows]

    def cancel(self, task_id: str, reason: str) -> ManualTask:
        """Close a task the owner no longer needs (e.g. a skipped plate). Uploads are kept."""
        task = self.get(task_id)
        if task.status in ("approved", "cancelled"):
            raise ManualTaskError("bad_state", f"task is {task.status}")
        self.conn.execute("UPDATE manual_tasks SET status='cancelled' WHERE id=?", (task_id,))
        self.log.emit("manual.cancelled", actor="user", episode_id=task.episode_id, stage=task.stage,
                      summary=f"Cancelled: {task.title} ({reason})", payload={"manual_task_id": task_id, "reason": reason})
        return self.get(task_id)

    def approve(self, task_id: str) -> ManualTask:
        task = self.get(task_id)
        if task.status != "uploaded":
            raise ManualTaskError("bad_state", f"task is {task.status}; upload first")
        self.conn.execute("UPDATE manual_tasks SET status='approved' WHERE id=?", (task_id,))
        self.log.emit("manual.approved", actor="user", episode_id=task.episode_id, stage=task.stage,
                      summary=f"You approved: {task.title}", payload={"manual_task_id": task_id},
                      artifacts=task.uploads)
        return self.get(task_id)
