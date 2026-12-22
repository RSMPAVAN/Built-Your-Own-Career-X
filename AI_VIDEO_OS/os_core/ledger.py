"""Cost rules: estimate before spending, record after, stop above the limit.

Two views (design 3.2): marginal cash (Colab units and voice credits are prepaid, so $0) and fully loaded.
The gate always uses the HIGH unit rate seen for an A100 and the fully loaded price.
Speeds are GPU seconds per finished second. LongCat 480p is based on a measured H100 run; LongCat 720p is
scaled from it, and LiveAct and FlashTalk come from published speeds. M3 replaces all four with measured numbers."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path

CU_PER_HOUR = (7.0, 13.1)     # lowest and highest A100 rate reported
USD_PER_CU = 11.79 / 100      # owner's price
SETUP_H, FRAMES_QA_H = 0.5, 0.6
RETAKE = 0.20
VOICE_USD_PER_10MIN = 1.80
EPISODE_LIMIT_USD = 5.00
SPEED = {"liveact": 5.0, "flashtalk": 12.5, "longcat_480p": 49.0, "longcat_720p": 120.0}


class OverBudget(RuntimeError):
    pass


@dataclass
class Estimate:
    engine: str
    generated_s: float
    finished_s: float
    hours: float
    cu_low: float
    cu_high: float
    usd_low: float
    usd_high: float

    @property
    def ok(self) -> bool:
        return self.usd_high <= EPISODE_LIMIT_USD


def estimate(engine: str, generated_s: float, finished_s: float, speed: float | None = None) -> Estimate:
    h = generated_s * (speed or SPEED[engine]) * (1 + RETAKE) / 3600 + SETUP_H + FRAMES_QA_H
    voice = VOICE_USD_PER_10MIN * finished_s / 600
    lo, hi = h * CU_PER_HOUR[0], h * CU_PER_HOUR[1]
    return Estimate(engine, round(generated_s, 1), round(finished_s, 1), round(h, 2), round(lo, 1), round(hi, 1),
                    round(lo * USD_PER_CU + voice, 2), round(hi * USD_PER_CU + voice, 2))


class Ledger:
    """Append-only SQLite (WAL). Triggers refuse edits and deletes."""

    def __init__(self, path: Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS entry(id INTEGER PRIMARY KEY, ts REAL NOT NULL, production TEXT NOT NULL,
            kind TEXT NOT NULL, cu REAL NOT NULL CHECK(cu>=0), usd_cash REAL NOT NULL CHECK(usd_cash>=0),
            usd_loaded REAL NOT NULL CHECK(usd_loaded>=0), note TEXT NOT NULL);
          CREATE TRIGGER IF NOT EXISTS no_edit BEFORE UPDATE ON entry BEGIN SELECT RAISE(ABORT,'append only'); END;
          CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON entry BEGIN SELECT RAISE(ABORT,'append only'); END;""")

    def record_gpu(self, production: str, cu: float, note: str) -> None:
        self._add(production, "gpu", cu, 0.0, cu * USD_PER_CU, note)

    def record_voice(self, production: str, usd_loaded: float, note: str, usd_cash: float = 0.0) -> None:
        self._add(production, "voice", 0.0, usd_cash, usd_loaded, note)

    def _add(self, *row) -> None:
        with self.db:
            self.db.execute("INSERT INTO entry(ts,production,kind,cu,usd_cash,usd_loaded,note) VALUES(?,?,?,?,?,?,?)",
                            (time.time(), *row))

    def total(self, production: str) -> dict:
        r = self.db.execute("SELECT COALESCE(SUM(cu),0),COALESCE(SUM(usd_cash),0),COALESCE(SUM(usd_loaded),0) "
                            "FROM entry WHERE production=?", (production,)).fetchone()
        return {"cu": round(r[0], 2), "usd_cash": round(r[1], 2), "usd_loaded": round(r[2], 2)}

    def require(self, production: str, est: Estimate) -> None:
        spent = self.total(production)["usd_loaded"]
        if spent + est.usd_high > EPISODE_LIMIT_USD:
            raise OverBudget(f"{production}: ${spent:.2f} spent + up to ${est.usd_high:.2f} for {est.engine} "
                             f"is over ${EPISODE_LIMIT_USD:.2f}")


def table(generated_s: float, finished_s: float) -> list[dict]:
    return [{**asdict(e), "ok": e.ok} for e in (estimate(k, generated_s, finished_s) for k in SPEED)]
