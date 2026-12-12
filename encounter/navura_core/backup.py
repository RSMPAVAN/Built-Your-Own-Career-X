"""Nightly backup (spec §16.2): `data/encounter.db`, `library/` and approved `out/`
folders to iCloud Drive; keep 14 days. Raw clips are disposable and never copied.

Run nightly by launchd: see `navura_core/backup_launchd.plist` (template; install steps inside).
"""

from __future__ import annotations

import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from navura_core.cost_ledger import IST
from navura_core.disk import is_approved

ICLOUD = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
DEFAULT_DEST = ICLOUD / "Navura" / "encounter-backups"
KEEP_DAYS = 14


@dataclass
class BackupResult:
    folder: Path
    copied: list[str] = field(default_factory=list)
    pruned: list[str] = field(default_factory=list)


def _sqlite_copy(src: Path, dst: Path) -> None:
    """Consistent copy of a live WAL database (SQLite online backup API)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(src)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def nightly_backup(root: Path, dest: Path = DEFAULT_DEST, *, keep_days: int = KEEP_DAYS,
                   now: datetime | None = None) -> BackupResult:
    now = now or datetime.now(timezone.utc)
    day = now.astimezone(IST).strftime("%Y-%m-%d")
    folder = dest / day
    tmp = dest / f".{day}.partial"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    res = BackupResult(folder=folder)
    db = root / "data" / "encounter.db"
    if db.exists():
        _sqlite_copy(db, tmp / "data" / "encounter.db")
        res.copied.append("data/encounter.db")
    lib = root / "library"
    if lib.is_dir():
        shutil.copytree(lib, tmp / "library", ignore=shutil.ignore_patterns("*.lock", ".*.tmp"))
        res.copied.append("library/")
    eps = root / "episodes"
    if eps.is_dir():
        for ep in sorted(p for p in eps.iterdir() if p.is_dir()):
            out = ep / "out"
            try:
                approved = is_approved(root, ep.name)
            except ValueError:
                continue
            if out.is_dir() and approved:
                shutil.copytree(out, tmp / "episodes" / ep.name / "out")
                res.copied.append(f"episodes/{ep.name}/out/")
    if folder.exists():
        shutil.rmtree(folder)
    tmp.rename(folder)  # a half-finished backup never looks complete
    cutoff = (now.astimezone(IST) - timedelta(days=keep_days)).strftime("%Y-%m-%d")
    for old in sorted(dest.iterdir()):
        if old.is_dir() and len(old.name) == 10 and old.name[4] == "-" and old.name < cutoff:
            shutil.rmtree(old)
            res.pruned.append(old.name)
    return res
