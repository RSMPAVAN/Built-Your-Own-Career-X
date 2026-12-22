"""Owner approvals. An approval is tied to the exact files it was given for: change them and it lapses."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from os_core.config import read_json, write_json

GATES = {"animatic": ["shots.json", "render/audio/master.wav"], "rough_cut": ["render/proxy.mp4"],
         "release": ["render/master.mp4"], "colab_rules": []}


def _digest(prod: Path, gate: str) -> str | None:
    h = hashlib.sha256()
    for rel in GATES[gate]:
        p = prod / rel
        if not p.exists():
            return None
        h.update(p.read_bytes())
    return h.hexdigest()


def approve(prod: Path, gate: str, words: str) -> dict:
    """words: what the owner actually said."""
    if not words.strip():
        raise ValueError("record the owner's own words")
    d = _digest(prod, gate)
    if d is None:
        raise FileNotFoundError(f"nothing to approve yet for {gate}")
    f = prod / "approvals.json"
    data = read_json(f) if f.exists() else {}
    data[gate] = {"digest": d, "words": words, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    write_json(f, data)
    return data[gate]


def approved(prod: Path, gate: str) -> bool:
    f = prod / "approvals.json"
    a = read_json(f).get(gate) if f.exists() else None
    return bool(a) and a["digest"] == _digest(prod, gate)
