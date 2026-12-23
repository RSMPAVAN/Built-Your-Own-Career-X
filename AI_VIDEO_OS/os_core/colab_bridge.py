"""Mac side of a Colab run: approvals and budget first, then one VM per engine, always released.

Every finished clip is copied to the Mac as soon as the VM reports it, checked against its sha256 and never made
again. That replaces the design's Google Drive checkpoint: no Drive sign-in on the VM. The VM also has its own
watchdog (colab/start.py), so a Mac that goes to sleep cannot leave a GPU running."""
from __future__ import annotations

import io
import json
import math
import re
import shutil
import subprocess
import tarfile
import time
from collections.abc import Callable
from pathlib import Path

from os_core import gates, ledger
from os_core.assets import sha256
from os_core.config import ROOT, read_json

TEST_CU = 30.0                # the owner's allowance for the whole engine test (design 3.2)
STALL_S, GRACE_S, HARD_MAX_S = 600, 180, 9000
SPEED_KEY = {"liveact": "liveact", "flashtalk": "flashtalk", "longcat": "longcat_480p"}
REMOTE = "/content/job"


class BridgeError(RuntimeError):
    pass


def cu(seconds: float) -> float:
    """Units at the highest A100 rate reported: the ledger never under-counts."""
    return seconds / 3600 * ledger.CU_PER_HOUR[1]


def test_estimate_s(engine: str, generated_s: float) -> float:
    return ledger.SETUP_H * 3600 + generated_s * ledger.SPEED[SPEED_KEY[engine]]


def colab(*args: str, timeout: float = 420) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["colab", *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return subprocess.CompletedProcess(e.cmd, 124, "", f"no answer in {timeout:g} s")


def verified(folder: Path, item: dict) -> bool:
    m, v = folder / f"{item['id']}.json", folder / f"{item['id']}.mp4"
    if not (m.exists() and v.exists()):
        return False
    d = read_json(m)
    return d["hash"] == item["hash"] and d["sha256"] == sha256(v)


def pack(job: dict, src: Path, dst: Path) -> Path:
    """job.json, the inputs of its items and the worker code. Nothing else leaves the Mac."""
    with tarfile.open(dst, "w:gz") as t:
        data = json.dumps(job).encode()
        info = tarfile.TarInfo("job.json")
        info.size = len(data)
        t.addfile(info, io.BytesIO(data))
        for rel in sorted({i[k] for i in job["items"] for k in ("image", "audio")}):
            t.add(src / rel, rel)
        for f in sorted((ROOT / "colab").rglob("*")):
            if f.is_file() and f.suffix in (".py", ".sh", ".env"):
                t.add(f, f"colab/{f.relative_to(ROOT / 'colab')}")
    return dst


def start_script(engine: str, hard_s: int, dst: Path) -> Path:
    text = (ROOT / "colab" / "start.py").read_text()
    for k, v in {"ENGINE": engine, "STALL": STALL_S, "HARD": hard_s, "GRACE": GRACE_S}.items():
        text = text.replace(f"@{k}@", str(v))
    if left := re.findall(r"@[A-Z]+@", text):
        raise BridgeError(f"start.py has unfilled values {left}")
    dst.write_text(text)
    return dst


def preflight(prod: Path, engine: str, items: list[dict], fps: int, led: ledger.Ledger) -> int:
    """Refuses before anything is rented. Returns the time limit in seconds."""
    for gate, what in (("animatic", "the preview is not approved, or it changed after the approval"),
                       ("colab_rules", "the owner has not decided on Colab's content rule")):
        if not gates.approved(prod, gate):
            raise BridgeError(f"stopped: {what}")
    if not shutil.which("colab"):
        raise BridgeError("stopped: the Colab command line is not installed")
    need = test_estimate_s(engine, sum(i["frames"] for i in items) / fps)
    left = TEST_CU - led.total(f"{prod.name}/bakeoff")["cu"]
    if cu(need + GRACE_S) > left:
        raise ledger.OverBudget(f"{engine} needs up to {cu(need + GRACE_S):.1f} units; {left:.1f} of {TEST_CU:g} are left")
    return int(min(HARD_MAX_S, need * 2, left / ledger.CU_PER_HOUR[1] * 3600 - GRACE_S))


def run(prod: Path, job: dict, src: Path, out: Path, led: ledger.Ledger, *, call: Callable = colab,
        clock: Callable = time.time, sleep: Callable = time.sleep, say: Callable = print, poll: float = 30) -> dict:
    """One engine, all of its missing clips. The VM is stopped and the units are recorded however this ends."""
    engine = job["engine"]
    out.mkdir(parents=True, exist_ok=True)
    todo = [i for i in job["items"] if not verified(out, i)]
    if not todo:
        return {"engine": engine, "made": 0, "left": [], "seconds": 0, "units_max": 0, "ended": "nothing to do"}
    hard = preflight(prod, engine, todo, job["fps"], led)
    name = f"navura-{prod.name}-{engine}"
    work = out / ".work"
    work.mkdir(exist_ok=True)
    pack({**job, "items": todo}, src, work / "job.tar.gz")

    def must(*a: str, **k) -> None:
        r = call(*a, **k)
        if r.returncode:
            raise BridgeError(f"colab {a[0]} failed: {(r.stderr or r.stdout).strip()[-400:]}")

    def fetch(remote: str) -> Path | None:
        p = work / Path(remote).name
        p.unlink(missing_ok=True)
        r = call("download", "-s", name, f"{REMOTE}/{remote}", str(p))
        return p if r.returncode == 0 and p.exists() else None

    def pull() -> None:
        for i in todo:
            if verified(out, i):
                continue
            m = fetch(f"out/{i['id']}.json")
            v = fetch(f"out/{i['id']}.mp4") if m else None
            if v and verified(work, i):                   # the video first: a half copy never looks finished
                v.replace(out / v.name)
                m.replace(out / m.name)
                say(f"{engine}: {i['id']} saved")

    t0, ended, vm, stopped = clock(), "unknown", None, True
    try:
        stopped = False                                   # from here on a VM may exist, even if `new` reports an error
        must("new", "-s", name, "--gpu", "A100", "--high-mem", timeout=600)
        must("upload", "-s", name, str(work / "job.tar.gz"), "/content/job.tar.gz", timeout=900)
        must("exec", "-s", name, "--timeout", "180", "-f", str(start_script(engine, hard, work / "start.py")))
        seen = clock()
        while True:
            sleep(poll)
            log, end, state = fetch("run.log"), fetch("exit.txt"), fetch("status.json")
            if log:
                seen = clock()
                log.replace(out / "run.log")
            if state:
                vm = read_json(state)
            pull()
            if end:
                ended = end.read_text().strip()
                break
            if clock() - t0 > hard + GRACE_S:
                ended = "time limit"
                break
            if clock() - seen > STALL_S:
                ended = "lost contact with the VM"
                break
    finally:
        for wait in (5, 15, 0):                           # an unreleased GPU costs units: try more than once
            r = call("stop", "-s", name)
            if r.returncode == 0:
                stopped = True
                break
            sleep(wait)
        sec = clock() - t0
        led.record_gpu(f"{prod.name}/bakeoff", round(cu(sec), 2),
                       f"{engine}: {sec:.0f} s of session at the highest A100 rate, {ended}")
        if not stopped:
            say(f"WARNING: could not confirm that {name} stopped. Check `colab sessions` now.")
    left = [i["id"] for i in job["items"] if not verified(out, i)]
    res = {"engine": engine, "made": len(todo) - len(left), "left": left, "seconds": round(sec), "units_max": round(cu(sec), 2),
           "ended": ended, "stopped": stopped, "worker_seconds": vm and round(vm["seconds"]), "vram_mib": vm and vm.get("vram")}
    made_s = sum(i["frames"] for i in todo if i["id"] not in left) / job["fps"]
    if vm and made_s and math.isfinite(vm["seconds"]):
        res["gpu_seconds_per_second"] = round(vm["seconds"] / made_s, 1)   # includes one model load
    return res
