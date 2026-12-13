"""Job runner (spec §10): loop the manifest, write outputs + results.json, resume after a
lost session (RunPod pod pre-empted, Kaggle 12 h limit).

    python -m gpu_jobs.lib.runner --job gpu_jobs/<job_id>/job.json --backend fake|dry-run|real

- Outputs go to `<out_dir>/<out_name>`, written to a temp name and renamed, so a file that
  exists is complete.
- `results.json` is rewritten atomically after every item: status, seconds, seed, backend
  versions, error. A re-run skips items already `ok` (or whose output already exists).
- One `PROGRESS {json}` line per item on stdout; the GPU bridge streams them into
  `gpu.progress` events. Stdlib only (runs on the pod and on Kaggle).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Callable

if __package__ in (None, ""):  # allow `python gpu_jobs/lib/runner.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from gpu_jobs.lib import manifest
from gpu_jobs.lib.backends import Backend, get_backend

RESULTS = "results.json"


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _atomic_json(path: Path, data: Any) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, path)


def load_results(out_dir: Path) -> dict[str, Any]:
    p = out_dir / RESULTS
    if p.exists():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            pass
    return {"items": {}}


def run_job(job_path: Path | str, backend: Backend, *, out_dir: Path | str | None = None,
            retries: int = 1, only: list[str] | None = None,
            progress: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    job_path = Path(job_path)
    job_dir = job_path.resolve().parent  # absolute: the real backend runs commands in a tmp work dir
    job = manifest.load(job_path)
    out = Path(out_dir) if out_dir else job_dir / "out"
    out.mkdir(parents=True, exist_ok=True)
    res = load_results(out)
    res.update({"job_id": job.job_id, "backend": backend.name, "provider": job.provider})
    res.setdefault("started_at", _now())
    res["session_started_at"] = _now()
    items = res.setdefault("items", {})
    emit = progress or (lambda d: print("PROGRESS " + json.dumps(d), flush=True))
    todo = [it for it in job.items if not only or it.shot_id in only]
    for n, it in enumerate(todo, 1):
        dst = out / it.out_name
        prev = items.get(it.out_name, {})
        if dst.exists() and dst.stat().st_size > 0 and prev.get("status") in ("ok", None):
            if prev.get("status") != "ok":
                items[it.out_name] = {"shot_id": it.shot_id, "status": "ok", "seconds": None,
                                      "out": it.out_name, "note": "found complete output on resume"}
            emit({"i": n, "n": len(todo), "shot_id": it.shot_id, "status": "skipped"})
            continue
        missing = [p for p in it.inputs if not (job_dir / p).exists()]
        if missing:
            items[it.out_name] = {"shot_id": it.shot_id, "status": "error", "seconds": 0.0,
                                  "error": f"missing inputs: {missing}", "attempts": 0}
            _atomic_json(out / RESULTS, res)
            emit({"i": n, "n": len(todo), "shot_id": it.shot_id, "status": "error"})
            continue
        attempts, err, info = 0, None, {}
        t0 = time.monotonic()
        while attempts <= retries:
            attempts += 1
            tmp = dst.with_name(f".tmp.{dst.name}")
            try:
                info = backend.run(it, job_dir, tmp) or {}
                if not tmp.exists() or tmp.stat().st_size == 0:
                    raise RuntimeError("backend wrote no output")
                os.replace(tmp, dst)
                err = None
                break
            except Exception as e:  # keep going with the rest of the batch
                err = f"{type(e).__name__}: {e}"
                info = {"trace": traceback.format_exc(limit=3)[-1500:]}
            finally:
                if tmp.exists():
                    tmp.unlink()
        secs = round(time.monotonic() - t0, 3)
        items[it.out_name] = {"shot_id": it.shot_id, "kind": it.kind, "status": "error" if err else "ok",
                              "seconds": secs, "attempts": attempts, "seed": it.seed,
                              "resolution": it.resolution, "out": it.out_name,
                              "versions": backend.versions(), **({"error": err} if err else {}),
                              **{k: v for k, v in info.items() if k != "trace" or err}}
        _atomic_json(out / RESULTS, res)
        emit({"i": n, "n": len(todo), "shot_id": it.shot_id, "status": items[it.out_name]["status"],
              "seconds": secs})
    ok = [v for v in items.values() if v.get("status") == "ok"]
    res["finished_at"] = _now()
    res["total_seconds"] = round(sum(v.get("seconds") or 0 for v in items.values()), 3)
    res["done"] = len(ok)
    res["failed"] = sum(1 for v in items.values() if v.get("status") == "error")
    _atomic_json(out / RESULTS, res)
    return res


def main(argv: list[str] | None = None, *, default_kind: str | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run a GPU job manifest (spec §10)")
    ap.add_argument("--job", required=True, type=Path, help="path to job.json")
    ap.add_argument("--out", type=Path, help="output dir (default: <job dir>/out)")
    ap.add_argument("--backend", default="real", choices=["real", "dry-run", "fake"])
    ap.add_argument("--retries", type=int, default=1)
    ap.add_argument("--only", nargs="*", help="shot ids to run")
    ap.add_argument("--dry-run", action="store_true", help="same as --backend dry-run")
    a = ap.parse_args(argv)
    name = "dry-run" if a.dry_run else a.backend
    backend = get_backend(name, default_kind=default_kind)
    out = a.out or a.job.parent / ("out_dryrun" if name == "dry-run" else "out")
    res = run_job(a.job, backend, out_dir=out, retries=a.retries, only=a.only)
    print(f"done={res['done']} failed={res['failed']} seconds={res['total_seconds']}")
    return 0 if res["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
