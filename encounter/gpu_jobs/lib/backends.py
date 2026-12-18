"""Pluggable model step for the runner.

- `real`     runs the command lines each kind documents (`gpu_jobs/<kind>/commands.py`),
             on the pod or in the Kaggle kernel, then moves the product into place.
- `dry-run`  builds the same command lines and writes them (JSON) as the "output", so the
             manifest, paths and commands can be checked on the Mac without a GPU.
- `fake`     writes a small deterministic placeholder (tests, recorded fixtures §21.6).

Pod layout (network volume, see `setup_pod.sh`): ENC_VOLUME (default /workspace) holds
`repos/<name>`, `weights/<name>`, `venvs/<name>`. Kaggle sets ENC_VOLUME=/kaggle/working/vol.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gpu_jobs.lib.manifest import JobItem

# kind -> module with `build(item, job_dir, work_dir, env) -> Plan` and `VERSIONS`
KIND_MODULES = {
    "talking": "gpu_jobs.talking_shot.commands",
    "upscale": "gpu_jobs.talking_shot.commands",
    "composite": "gpu_jobs.composite.commands",
    "voice_convert": "gpu_jobs.voice_convert.commands",
    "avatar": "gpu_jobs.avatar_longcat.commands",
}


@dataclass
class Plan:
    """Ordered shell steps; `product` is the file the last step leaves in work_dir."""
    steps: list[list[str]]
    product: Path
    files: dict[str, str] | None = None  # extra files to write before running (name -> text)


def volume() -> Path:
    return Path(os.environ.get("ENC_VOLUME", "/workspace"))


def module_for(kind: str):
    return importlib.import_module(KIND_MODULES[kind])


class Backend:
    name = "base"

    def run(self, item: JobItem, job_dir: Path, out_tmp: Path) -> dict[str, Any]:
        raise NotImplementedError

    def versions(self) -> dict[str, str]:
        return {}


class FakeBackend(Backend):
    """Deterministic placeholder bytes: hash of item + input contents."""
    name = "fake"

    def __init__(self, fail_on: set[str] | None = None, sleep: float = 0.0):
        self.fail_on = fail_on or set()
        self.sleep = sleep
        self.calls: list[str] = []

    def run(self, item, job_dir, out_tmp):
        self.calls.append(item.shot_id)
        if item.shot_id in self.fail_on:
            raise RuntimeError(f"fake failure for {item.shot_id}")
        if self.sleep:
            import time
            time.sleep(self.sleep)
        h = hashlib.sha256(json.dumps([item.shot_id, item.kind, item.seed, item.resolution]).encode())
        for p in item.inputs:
            h.update((job_dir / p).read_bytes())
        out_tmp.write_bytes(b"FAKE " + h.hexdigest().encode() + b"\n")
        return {"fake": True}

    def versions(self):
        return {"backend": "fake"}


class DryRunBackend(Backend):
    name = "dry-run"

    def run(self, item, job_dir, out_tmp):
        mod = module_for(item.kind)
        work = Path(tempfile.gettempdir()) / "enc_dry" / item.shot_id
        plan = mod.build(item, job_dir, work, volume())
        out_tmp.write_text(json.dumps({"steps": plan.steps, "product": str(plan.product),
                                       "files": plan.files or {}}, indent=1))
        return {"steps": len(plan.steps)}

    def versions(self):
        return {"backend": "dry-run"}


def run_streamed(cmd: list[str], cwd: Path, timeout_s: float) -> tuple[int, str]:
    """Run a step with its output streamed to our stdout (job.log on the pod), so the bridge
    sees live progress and a hang is visible. Progress bars' carriage returns become new lines.
    Killed after timeout_s (2026-12-17: a step hung silently for 5 h with output captured)."""
    import threading
    import time

    p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    tail: list[str] = []

    def pump():
        buf = b""
        for chunk in iter(lambda: p.stdout.read1(4096), b""):
            buf += chunk.replace(b"\r", b"\n")
            *lines, buf = buf.split(b"\n")
            for ln in lines:
                t = ln.decode("utf-8", "replace").rstrip()
                if t:
                    print(t, flush=True)
                    tail.append(t)
                    del tail[:-40]

    th = threading.Thread(target=pump, daemon=True)
    th.start()
    t0 = time.monotonic()
    while p.poll() is None:
        if time.monotonic() - t0 > timeout_s:
            p.kill()
            p.wait()
            th.join(5)
            return -9, f"timed out after {timeout_s:.0f} s\n" + "\n".join(tail)
        time.sleep(2)
    th.join(10)
    return p.returncode, "\n".join(tail)


def keep_partials(work: Path, out_dir: Path, shot_id: str) -> list[Path]:
    """Copy media made by earlier steps to <out_dir>/<shot_id>.partial.<name> (fetched with out/)."""
    kept = []
    for f in sorted(work.glob("*")):
        if f.is_file() and f.suffix.lower() in (".mp4", ".png", ".wav"):
            dst = out_dir / f"{shot_id}.partial.{f.name}"
            shutil.copy2(f, dst)
            kept.append(dst)
    return kept


class RealBackend(Backend):
    name = "real"

    def __init__(self, default_kind: str | None = None):
        self.default_kind = default_kind
        self._versions: dict[str, str] = {}

    def run(self, item, job_dir, out_tmp):
        mod = module_for(item.kind)
        self._versions.update(getattr(mod, "VERSIONS", {}))
        work = Path(tempfile.mkdtemp(prefix=f"enc_{item.shot_id}_"))
        try:
            plan = mod.build(item, job_dir, work, volume())
            for name, text in (plan.files or {}).items():
                (work / name).write_text(text)
            limit = float(item.params.get("step_timeout_s", 3 * 3600))
            for n, cmd in enumerate(plan.steps):
                code, tail = run_streamed(cmd, work, limit)
                if code != 0:
                    if n > 0:  # keep what the earlier steps made (a raw clip costs GPU time)
                        keep_partials(work, Path(out_tmp).parent, item.shot_id)
                    raise RuntimeError(f"{Path(cmd[0]).name} exit {code}: {tail[-800:]}")
            if not plan.product.exists():
                raise RuntimeError(f"expected product {plan.product} not found")
            shutil.move(str(plan.product), out_tmp)
            return {"steps": len(plan.steps)}
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def versions(self):
        return dict(self._versions)


def get_backend(name: str, *, default_kind: str | None = None) -> Backend:
    if name == "fake":
        return FakeBackend()
    if name == "dry-run":
        return DryRunBackend()
    if name == "real":
        return RealBackend(default_kind)
    raise ValueError(f"unknown backend {name}")
