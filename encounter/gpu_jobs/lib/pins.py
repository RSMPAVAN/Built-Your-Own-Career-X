"""Read gpu_jobs/pins.env (stdlib only)."""

from __future__ import annotations

from pathlib import Path

PINS_PATH = Path(__file__).resolve().parents[1] / "pins.env"
PLACEHOLDER = "TODO_CONFIRM_M6"


def load(path: Path = PINS_PATH) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            out[k.strip()] = v.strip()
    return out


def unconfirmed(path: Path = PINS_PATH) -> list[str]:
    return sorted(k for k, v in load(path).items() if PLACEHOLDER in v)


def versions(*keys: str) -> dict[str, str]:
    p = load()
    return {k: p.get(k, "") for k in keys}
