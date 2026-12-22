"""Paths, the delivery profile and the project files. No show or character name lives in os_core."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "projects"
SR = 48000


@dataclass(frozen=True)
class Profile:
    fps: int = 24
    width: int = 1920
    height: int = 1080
    max_seconds: int = 600
    lufs: float = -14.0
    true_peak: float = -1.0
    max_enlarge: float = 1.5      # a generated person is never enlarged more than this in the final picture
    split_talking: float = 0.57
    split_reaction: float = 0.18
    split_broll: float = 0.25
    max_talking_s: float = 10.0


def read_json(p: Path) -> dict:
    return json.loads(Path(p).read_text())


def write_json(p: Path, data) -> Path:
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    return p


@dataclass(frozen=True)
class Project:
    id: str

    @property
    def dir(self) -> Path:
        return PROJECTS / self.id

    @property
    def profile(self) -> Profile:
        p = Profile(**read_json(self.dir / "bible" / "delivery_profile.json"))
        if p.width * 9 != p.height * 16:
            raise ValueError(f"the master is 16:9 only, not {p.width}x{p.height}")
        return p

    def production(self, prod: str) -> Path:
        return self.dir / "productions" / prod

    def path(self, rel: str) -> Path:
        return self.dir / rel
