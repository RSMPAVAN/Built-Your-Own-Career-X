"""Manual tasks (spec §8 stages 7/9/11, §14.6 page 6): work only the owner can do,
for example a Gemini Nano Banana image. request -> upload -> approve.

A node `request()`s (idempotent on key) and `interrupt()`s; `GraphRuntime.upload_manual`
stores the files and resumes the graph. Events: manual.requested / uploaded / picked / approved / cancelled.

Image requests (owner rule 2026-12-13): one task per picture (`slot`). The system gives the reference
images and the prompt; the owner generates in the Gemini app and uploads one or more versions with any
file names. Each uploaded image is cleaned (Gemini mark cropped out) and, when `face_refs` are set,
face-checked; the system then picks the best version (`picked`, `pick_reason`). The owner may overrule
with `pick()`; registered pick hooks (e.g. the wardrobe installer) re-run on every pick.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from typing import Callable

from ulid import ULID

from navura_core.contract import ManualTask
from navura_core.db import register_schema
from navura_core.events import EventLog, now_iso

ALLOWED_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".wav", ".mp3", ".mp4", ".json", ".txt", ".eml"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
# columns added after M2 (ALTER TABLE on old databases)
EXTRA_COLUMNS = {"slot": "TEXT", "face_refs": "TEXT NOT NULL DEFAULT '[]'", "checks": "TEXT NOT NULL DEFAULT '{}'",
                 "picked": "TEXT", "pick_reason": "TEXT", "picked_by": "TEXT", "expect_16x9": "INTEGER NOT NULL DEFAULT 1",
                 "consent": "TEXT"}
# key prefix -> callable(ManualTasks, ManualTask) run after every pick (system or owner)
PICK_HOOKS: dict[str, Callable] = {}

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
    d.pop("face_refs", None)
    d.pop("expect_16x9", None)
    d["reference_paths"] = json.loads(d["reference_paths"])
    d["uploads"] = json.loads(d["uploads"])
    d["checks"] = json.loads(d.get("checks") or "{}")
    d["consent"] = json.loads(d["consent"]) if d.get("consent") else None
    return ManualTask(**d)


def register_pick_hook(key_prefix: str, fn: Callable) -> None:
    PICK_HOOKS[key_prefix] = fn


class ManualTasks:
    def __init__(self, conn: sqlite3.Connection, log: EventLog, root: Path):
        self.conn, self.log, self.root = conn, log, Path(root)
        have = {r[1] for r in self.conn.execute("PRAGMA table_info(manual_tasks)")}
        for col, decl in EXTRA_COLUMNS.items():
            if have and col not in have:
                self.conn.execute(f"ALTER TABLE manual_tasks ADD COLUMN {col} {decl}")

    def _key(self, task_id: str) -> str | None:
        r = self.conn.execute("SELECT key FROM manual_tasks WHERE id=?", (task_id,)).fetchone()
        return r["key"] if r else None

    def request(self, *, title: str, prompt: str, kind: str = "nano_banana", episode_id: str | None = None,
                stage: str | None = None, reference_paths: list[str] | None = None,
                key: str | None = None, slot: str | None = None, face_refs: list[str] | None = None,
                expect_16x9: bool = True) -> tuple[ManualTask, bool]:
        if key:
            r = self.conn.execute("SELECT * FROM manual_tasks WHERE key=?", (key,)).fetchone()
            if r and r["status"] == "cancelled":  # asked for again after a cancel: open it again
                self.conn.execute("UPDATE manual_tasks SET status='requested', title=?, prompt=?, reference_paths=?,"
                                  " slot=?, face_refs=?, expect_16x9=? WHERE id=?",
                                  (title, prompt, json.dumps(reference_paths or []), slot, json.dumps(face_refs or []),
                                   int(expect_16x9), r["id"]))
                self.log.emit("manual.requested", actor="system", episode_id=episode_id, stage=stage,
                              summary=f"Manual task for you: {title}", payload={"manual_task_id": r["id"], "kind": kind},
                              artifacts=reference_paths or [])
                return self.get(r["id"]), True
            if r:
                return _row(r), False
        tid = str(ULID())
        self.conn.execute(
            "INSERT INTO manual_tasks (id, key, episode_id, stage, kind, title, prompt, reference_paths, status, created_at,"
            " slot, face_refs, expect_16x9) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (tid, key, episode_id, stage, kind, title, prompt, json.dumps(reference_paths or []), "requested", now_iso(),
             slot, json.dumps(face_refs or []), int(expect_16x9)))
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
        checks = {k: v.model_dump() for k, v in task.checks.items()}
        for f in map(Path, files):
            if not f.is_file():
                raise ManualTaskError("missing_file", f"{f} is not a file")
            if f.suffix.lower() not in ALLOWED_SUFFIXES:
                raise ManualTaskError("bad_type", f"{f.name}: type {f.suffix} not accepted")
            dest = base / f.name
            if task.kind == "nano_banana" and f.suffix.lower() in IMAGE_SUFFIXES:
                dest = self._clean_image(task_id, f, base, checks)
            else:
                shutil.copyfile(f, dest)
            rel = str(dest.relative_to(self.root))
            if rel not in stored:
                stored.append(rel)
        self.conn.execute("UPDATE manual_tasks SET status='uploaded', uploads=?, checks=? WHERE id=?",
                          (json.dumps(stored), json.dumps(checks), task_id))
        self.log.emit("manual.uploaded", actor="user", episode_id=task.episode_id, stage=task.stage,
                      summary=f"You uploaded {len(files)} file(s) for: {task.title}",
                      payload={"manual_task_id": task_id}, artifacts=stored)
        if checks and task.picked_by != "owner":
            self._system_pick(task_id)
        return self.get(task_id)

    def _clean_image(self, task_id: str, src: Path, base: Path, checks: dict) -> Path:
        """Keep the original under originals/, store the cleaned copy, record the checks."""
        from navura_core.media.image_check import clean  # noqa: PLC0415 - OpenCV import only when needed

        r = self.conn.execute("SELECT face_refs, expect_16x9 FROM manual_tasks WHERE id=?", (task_id,)).fetchone()
        refs = [self.root / p for p in json.loads(r["face_refs"] or "[]") if (self.root / p).exists()]
        orig = base / "originals" / src.name
        orig.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, orig)
        dest = base / (src.stem + ".png")
        try:
            chk = clean(orig, dest, face_refs=refs or None, expect_16x9=bool(r["expect_16x9"])).to_dict()
        except ValueError:  # unreadable: keep the file as sent and say so on the card
            dest = base / src.name
            shutil.copyfile(src, dest)
            chk = {"width": 0, "height": 0, "out_width": 0, "out_height": 0,
                   "notes": ["could not read this image; upload it again as PNG or JPG"]}
        checks[str(dest.relative_to(self.root))] = chk
        return dest

    def _system_pick(self, task_id: str) -> None:
        from navura_core.media.image_check import pick_best  # noqa: PLC0415

        task = self.get(task_id)
        path, why = pick_best({k: v.model_dump() for k, v in task.checks.items() if v.out_width > 0})
        if path:
            self._set_pick(task, path, why, "system")

    def pick(self, task_id: str, path: str, by: str = "owner") -> ManualTask:
        """The owner overrules the system's pick (any status but requested/cancelled)."""
        task = self.get(task_id)
        if task.status in ("requested", "cancelled"):
            raise ManualTaskError("bad_state", f"task is {task.status}")
        if path not in task.uploads:
            raise ManualTaskError("not_uploaded", f"{path} is not one of this task's uploads")
        self._set_pick(task, path, "owner's choice" if by == "owner" else "system", by)
        return self.get(task_id)

    def _set_pick(self, task: ManualTask, path: str, why: str, by: str) -> None:
        self.conn.execute("UPDATE manual_tasks SET picked=?, pick_reason=?, picked_by=? WHERE id=?",
                          (path, why, by, task.id))
        who = "You picked" if by == "owner" else "System picked"
        self.log.emit("manual.picked", actor="user" if by == "owner" else "system", episode_id=task.episode_id,
                      stage=task.stage, summary=f"{who} {Path(path).name} for: {task.title} ({why})",
                      payload={"manual_task_id": task.id, "picked": path, "by": by}, artifacts=[path])
        key = self._key(task.id) or ""
        for prefix, fn in PICK_HOOKS.items():
            if key.startswith(prefix):
                fn(self, self.get(task.id))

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

    def set_consent(self, task_id: str, consent: dict, *, reopen: bool = False) -> ManualTask:
        """Store the consent card's verdict; `reopen` puts a rejected task back to requested so the
        owner can upload a better email (the episode waits on it again)."""
        task = self.get(task_id)
        self.conn.execute("UPDATE manual_tasks SET consent=?" + (", status='requested'" if reopen else "") + " WHERE id=?",
                          (json.dumps(consent), task_id))
        if reopen:
            self.log.emit("manual.requested", actor="system", episode_id=task.episode_id, stage=task.stage,
                          summary=f"Upload again: {task.title}", payload={"manual_task_id": task_id, "kind": task.kind})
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
