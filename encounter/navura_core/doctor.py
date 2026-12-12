"""`enc doctor`: setup and health check (spec Part A9).

Each check names the milestone that first needs it. A failing check is red when
that milestone is at or before the target milestone, and amber otherwise.
Secrets are never printed: only whether a key is present or valid.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from navura_core.envfile import PROJECT_ROOT, read_env

GREEN, AMBER, RED = "green", "amber", "red"


@dataclass
class Check:
    name: str
    needed_by: int  # milestone number that first needs this line
    run: Callable[[], tuple[bool, str]]
    network: bool = False


@dataclass
class Result:
    name: str
    needed_by: int
    status: str
    detail: str


def _cmd(*args: str, timeout: float = 15) -> tuple[int, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return p.returncode, (p.stdout + p.stderr).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


# ---- individual checks -------------------------------------------------------

def check_python() -> tuple[bool, str]:
    v = sys.version_info
    return (v.major, v.minor) == (3, 11), f"{v.major}.{v.minor}.{v.micro} at {sys.executable}"


def check_node() -> tuple[bool, str]:
    code, out = _cmd("node", "--version")
    if code:
        return False, "node not found"
    major = int(out.lstrip("v").split(".")[0])
    return major == 22, out


def check_ffmpeg() -> tuple[bool, str]:
    code, out = _cmd("ffmpeg", "-version")
    return code == 0, out.splitlines()[0] if code == 0 else "ffmpeg not found"


def check_gh_auth() -> tuple[bool, str]:
    if not shutil.which("gh"):
        return False, "gh not installed"
    code, _ = _cmd("gh", "auth", "status")
    return code == 0, "logged in" if code == 0 else "run: gh auth login"


def _env_keys(*keys: str) -> Callable[[], tuple[bool, str]]:
    def run() -> tuple[bool, str]:
        env = read_env()
        missing = [k for k in keys if not env.get(k)]
        return not missing, "present" if not missing else "missing: " + ", ".join(missing)

    return run


def check_disk() -> tuple[bool, str]:
    free_gb = shutil.disk_usage(PROJECT_ROOT).free / 1e9
    return free_gb > 100, f"{free_gb:.0f} GB free (need > 100 GB)"


def check_elevenlabs() -> tuple[bool, str]:
    key = read_env().get("ELEVENLABS_API_KEY")
    if not key:
        return False, "ELEVENLABS_API_KEY missing"
    try:
        r = httpx.get(
            "https://api.elevenlabs.io/v1/user/subscription",
            headers={"xi-api-key": key},
            timeout=10,
        )
    except httpx.HTTPError as e:
        return False, f"unreachable: {type(e).__name__}"
    if r.status_code != 200:
        try:
            msg = r.json()["detail"]["message"].replace(key, "<key>")
        except (ValueError, KeyError, TypeError):
            msg = ""
        return False, f"key rejected (HTTP {r.status_code})" + (f": {msg[:160]}" if msg else "")
    sub = r.json()
    left = sub.get("character_limit", 0) - sub.get("character_count", 0)
    return True, f"valid, {sub.get('tier', '?')} tier, {left} credits left"


def check_runpod() -> tuple[bool, str]:
    env = read_env()
    key, volume = env.get("RUNPOD_API_KEY"), env.get("RUNPOD_NETWORK_VOLUME_ID")
    ssh = Path(os.path.expanduser(env.get("SSH_KEY_PATH") or "~/.ssh/id_ed25519"))
    problems = []
    if not ssh.exists():
        problems.append(f"SSH key {ssh} missing")
    if not key:
        problems.append("RUNPOD_API_KEY missing")
    if not volume:
        problems.append("RUNPOD_NETWORK_VOLUME_ID missing")
    if problems:
        return False, "; ".join(problems)
    try:
        r = httpx.post(
            "https://api.runpod.io/graphql",
            headers={"Authorization": f"Bearer {key}"},
            json={"query": "query { myself { networkVolumes { id } } }"},
            timeout=10,
        )
    except httpx.HTTPError as e:
        return False, f"unreachable: {type(e).__name__}"
    if r.status_code != 200 or "errors" in r.json():
        return False, f"key rejected (HTTP {r.status_code})"
    ids = {v["id"] for v in r.json()["data"]["myself"].get("networkVolumes") or []}
    if volume not in ids:
        return False, "key valid, but network volume not found on this account"
    return True, "key valid, SSH key present, network volume found"


def check_kaggle() -> tuple[bool, str]:
    token = Path.home() / ".kaggle" / "kaggle.json"
    if token.exists():
        mode = token.stat().st_mode & 0o777
        return mode == 0o600, "~/.kaggle/kaggle.json" + ("" if mode == 0o600 else " (run chmod 600)")
    if read_env().get("KAGGLE_API_TOKEN"):
        return True, "KAGGLE_API_TOKEN in .env"
    return False, "no ~/.kaggle/kaggle.json or KAGGLE_API_TOKEN"


def check_sheets(send_test_row: bool = False, *, transport: httpx.BaseTransport | None = None,
                 outbox: Path | None = None) -> tuple[bool, str]:
    """Sheets mirror (§15). With `send_test_row` (plain `enc doctor`, not /health), one test row goes
    through the real SheetsWriter and outbox, so it keeps the seq order the script dedupes on.
    The URL and secret never appear in the detail."""
    env = read_env()
    if env.get("SHEETS_LOG_ENABLED", "true").lower() != "true":
        return True, "disabled (SHEETS_LOG_ENABLED=false)"
    url, secret = env.get("SHEETS_LOG_URL"), env.get("SHEETS_LOG_SECRET")
    if not url or not secret:
        return False, "SHEETS_LOG_URL / SHEETS_LOG_SECRET missing (see docs/handoff/backend.md: deploy Code.gs)"
    if not send_test_row:
        return True, "URL and secret set (enc doctor sends a test row)"
    from ulid import ULID

    from navura_core.contract import Event
    from navura_core.events import now_iso
    from navura_core.sheets_log.writer import DEFAULT_OUTBOX, SheetsWriter

    def clean(text: str) -> str:
        for s in (url, secret):
            text = text.replace(s, "***")
        return text

    w = SheetsWriter.from_env(env, outbox=outbox or DEFAULT_OUTBOX, transport=transport, timeout_s=20)
    try:
        w.enqueue(Event(id=str(ULID()), ts=now_iso(), type="doctor.test_row", actor="system",
                        summary="enc doctor: Sheets mirror test row"))
        sent = w.flush_once()
    finally:
        w.close()
    if w.last_error:
        return False, clean(f"test row not confirmed: {w.last_error}; it stays in the outbox and goes out later")
    if not sent:
        return False, "the script replied but confirmed no rows (check LOG_SECRET and the deployment)"
    return True, f"test row confirmed ({sent} row(s) sent from the outbox)"


ASSETS = [
    "assets/locked/studio/plate_master.png",
    "assets/locked/brand/logo_full.png",
    "assets/locked/brand/logo_mark.png",
    "assets/locked/voice/nithya_voice_ref_trim.wav",
]


def check_assets() -> tuple[bool, str]:
    missing = [a for a in ASSETS if not (PROJECT_ROOT / a).exists()]
    anchors = list((PROJECT_ROOT / "assets/locked/anchor").glob("w*.png"))
    if not anchors:
        missing.append("assets/locked/anchor/w*.png")
    return not missing, "present" if not missing else "missing: " + ", ".join(missing)


# Part A4 items: (label, how to detect)
# One skill per A4 pack (the rest of each pack is listed in skills-lock.json).
SKILL_DIRS = [
    "skill-creator", "frontend-design", "web-design-guidelines", "impeccable",
    "design-taste-frontend", "ui-ux-pro-max", "humanizer", "hook-generator", "viral-hooks",
    "copywriting", "last30days", "agent-reach", "hormozi-offer", "caveman", "hyperframes",
    "llm-council",
]
MCP_SERVERS = ["context7", "playwright", "shadcn"]
PLUGINS = ["superpowers"]


def check_plugins() -> tuple[bool, str]:
    claude = PROJECT_ROOT / ".claude"
    missing: list[str] = []
    skills = {p.name for p in (claude / "skills").glob("*") if p.is_dir()}
    missing += [f"skill:{s}" for s in SKILL_DIRS if s not in skills]
    lock = PROJECT_ROOT / "skills-lock.json"
    locked = json.loads(lock.read_text()).get("skills", {}) if lock.exists() else {}
    missing += [f"skill:{s} (in skills-lock.json, not on disk)" for s in locked if s not in skills]
    mcp = PROJECT_ROOT / ".mcp.json"
    servers = json.loads(mcp.read_text()).get("mcpServers", {}) if mcp.exists() else {}
    missing += [f"mcp:{s}" for s in MCP_SERVERS if s not in servers]
    settings = claude / "settings.json"
    enabled = json.loads(settings.read_text()).get("enabledPlugins", {}) if settings.exists() else {}
    missing += [f"plugin:{p}" for p in PLUGINS if not any(k.split("@")[0] == p and v for k, v in enabled.items())]
    # Agent templates until M3 rewrites them into .claude/agents/<role>.md (§19).
    templates = PROJECT_ROOT / "verticals/encounter/agents/templates"
    if not any((claude / "agents").glob("*.md")) and len(list(templates.glob("*.md"))) < 2:
        missing.append("agent templates")
    n = len(skills)
    return not missing, f"{n} skills, {len(servers)} MCP servers, {sum(bool(v) for v in enabled.values())} plugins" + ("" if not missing else "; missing: " + ", ".join(missing))


CHECKS: list[Check] = [
    Check("Python 3.11", 0, check_python),
    Check("Node 22", 0, check_node),
    Check("ffmpeg", 0, check_ffmpeg),
    Check("gh auth", 0, check_gh_auth),
    Check("Disk free > 100 GB", 0, check_disk),
    Check("Plugins / skills / MCPs (A4)", 0, check_plugins),
    Check("Sheets web app", 2, check_sheets),
    Check("Assets (A6)", 4, check_assets),
    Check("HF token", 5, _env_keys("HF_TOKEN")),
    Check("ElevenLabs key + credits", 5, check_elevenlabs, network=True),
    Check("RunPod key + SSH key + volume", 6, check_runpod, network=True),
    Check("Kaggle token", 6, check_kaggle),
]


def run_checks(target_milestone: int = 1, offline: bool = False, *, sheets_test_row: bool = False) -> list[Result]:
    """`sheets_test_row`: send one real row to the Sheets web app (the CLI does, /health never)."""
    results = []
    for c in CHECKS:
        if offline and c.network:
            results.append(Result(c.name, c.needed_by, AMBER, "skipped (--offline)"))
            continue
        try:
            ok, detail = check_sheets(send_test_row=sheets_test_row) if c.run is check_sheets else c.run()
        except Exception as e:  # a broken check must never crash the doctor
            ok, detail = False, f"check error: {type(e).__name__}"
        status = GREEN if ok else (RED if c.needed_by <= target_milestone else AMBER)
        results.append(Result(c.name, c.needed_by, status, detail))
    return results
