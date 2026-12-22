"""Asset lock: every picture and voice the OS may use is listed in projects/<id>/assets.json with its sha256.
Code asks for an asset by id. A file that is missing, changed or not listed cannot get into a video."""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import cv2

from os_core.config import Project, read_json, write_json

IMAGE = {".png", ".jpg", ".jpeg"}


class AssetError(RuntimeError):
    pass


def sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def _check_picture(role: str, src: Path) -> list[int]:
    img = cv2.imread(str(src))
    if img is None:
        raise AssetError(f"cannot read {src}")
    h, w = img.shape[:2]
    if role in ("plate", "frame"):
        if abs(w / h - 16 / 9) > 0.02:
            raise AssetError(f"{src.name} is {w}x{h}, not 16:9")
        if w < 1600:
            raise AssetError(f"{src.name} is only {w} px wide; plates and frames need 1600 or more")
    return [w, h]


def import_assets(project: Project, sources: list[dict], base: Path) -> dict:
    """sources: [{id, role, src, dst, local_only?, note?, ...}]. Copies, checks, hashes, refuses duplicates."""
    out, seen = {}, {}
    for s in sources:
        src, dst = base / s["src"], project.path(s["dst"])
        if not src.exists():
            raise AssetError(f"missing source {src}")
        digest = sha256(src)
        if digest in seen:
            raise AssetError(f"{s['id']} is the same file as {seen[digest]}")
        seen[digest] = s["id"]
        entry = {k: v for k, v in s.items() if k not in ("id", "src", "dst")}
        if src.suffix.lower() in IMAGE:
            entry["size"] = _check_picture(s["role"], src)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or sha256(dst) != digest:
            shutil.copyfile(src, dst)
        out[s["id"]] = {**entry, "path": s["dst"], "sha256": digest}
    write_json(project.path("assets.json"), out)
    return out


def verify(project: Project) -> list[str]:
    """Problems, one per line; empty = every locked asset is present and unchanged."""
    bad = []
    for k, a in read_json(project.path("assets.json")).items():
        p = project.path(a["path"])
        if not p.exists():
            bad.append(f"{k}: missing" + (" (kept on the owner's Mac only)" if a.get("local_only") else ""))
        elif sha256(p) != a["sha256"]:
            bad.append(f"{k}: changed since it was locked")
    return bad


def get(project: Project, asset_id: str) -> tuple[Path, dict]:
    reg = read_json(project.path("assets.json"))
    if asset_id not in reg:
        raise AssetError(f"'{asset_id}' is not a locked asset")
    a = reg[asset_id]
    p = project.path(a["path"])
    if not p.exists() or sha256(p) != a["sha256"]:
        raise AssetError(f"'{asset_id}' is missing or changed")
    return p, a


SHEET = ["wide", "long_room", "two_shot", "anchor_view", "guest_view", "anchor_close", "guest_close", "overhead", "table"]


def cut_sheet(sheet: Path, dst: Path) -> list[Path]:
    """The 3x3 angle sheet as nine named layout guides. Guides only: the panels are ~557 px wide and labelled."""
    img = cv2.imread(str(sheet))
    h, w = img.shape[:2]
    dst.mkdir(parents=True, exist_ok=True)
    out = []
    for i, name in enumerate(SHEET):
        r, c = divmod(i, 3)
        y0, y1, x0, x1 = h * r // 3 + 3, h * (r + 1) // 3 - 3, w * c // 3 + 3, w * (c + 1) // 3 - 3
        p = dst / f"{name}.png"
        cv2.imwrite(str(p), img[y0:y1, x0:x1])
        out.append(p)
    return out
