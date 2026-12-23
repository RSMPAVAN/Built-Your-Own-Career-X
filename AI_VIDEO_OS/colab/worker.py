"""Runs on the VM with plain Python: GPU check, one engine process for the whole job, one file per finished shot.

job.json: {"engine", "size": [w, h], "fps", "items": [{"id", "image", "audio", "prompt", "seed", "frames", "hash"}]}
The engine loads its model once and loops over the items. As each clip is complete it is moved to out/<id>.mp4 with
out/<id>.json (hash, sha256). A clip whose hash is already in out/ is not made again."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path(os.environ.get("NAVURA_WORK", "/content/engine"))
MIN_VRAM_MIB = 38_000


def vram() -> int:
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=20)
        return int(r.stdout.split()[0])
    except (OSError, IndexError, ValueError, subprocess.TimeoutExpired):
        return 0


def guard(mib: int) -> None:
    if mib < MIN_VRAM_MIB:
        sys.exit(f"GPU GUARD: {mib} MiB of video memory, {MIN_VRAM_MIB} needed. Stopping before any work.")


def pending(job: dict, out: Path) -> list[dict]:
    def done(it: dict) -> bool:
        m = out / f"{it['id']}.json"
        return m.exists() and (out / f"{it['id']}.mp4").exists() and json.loads(m.read_text())["hash"] == it["hash"]
    return [it for it in job["items"] if not done(it)]


def command(job: dict, items: list[dict], root: Path, raw: Path, mib: int) -> tuple[list[str], dict[str, Path]]:
    """The engine process and where it leaves each clip."""
    py, repo, wts, (w, h) = str(WORK / "venv/bin/python"), WORK / "repo", WORK / "weights", job["size"]
    if job["engine"] == "liveact":
        spec = [{"prompt": i["prompt"], "cond_image": str(root / i["image"]), "cond_audio": str(root / i["audio"])} for i in items]
        (raw / "input.json").write_text(json.dumps(spec))
        cmd = [py, str(repo / "generate.py"), "--size", f"{w}*{h}", "--fps", str(job["fps"]), "--audio_cfg", "1.7",
               "--ckpt_dir", str(wts / "LiveAct"), "--wav2vec_dir", str(wts / "wav2vec"), "--t5_cpu",
               "--seed", str(items[0]["seed"]), "--input_json", str(raw / "input.json")]
        if mib < 60_000:
            cmd.append("--block_offload")
        return cmd, {i["id"]: raw / f"{Path(i['image']).stem}_{Path(i['audio']).stem}.mp4" for i in items}
    (raw / "items.json").write_text(json.dumps([{**i, "image": str(root / i["image"]), "audio": str(root / i["audio"]),
                                                 "out": str(raw / f"{i['id']}.mp4")} for i in items]))
    loop = str(HERE / "loops" / f"{job['engine']}.py")
    env = [str(raw / "items.json"), str(wts), str(w), str(h), str(mib)]
    if job["engine"] == "longcat":
        return [str(WORK / "venv/bin/torchrun"), "--nproc_per_node", "1", loop, *env], {i["id"]: raw / f"{i['id']}.mp4" for i in items}
    return [py, loop, *env], {i["id"]: raw / f"{i['id']}.mp4" for i in items}


def complete(p: Path) -> bool:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    return r.returncode == 0 and bool(r.stdout.strip())


def status(root: Path, **kw) -> None:
    tmp = root / "status.tmp"
    tmp.write_text(json.dumps({"at": time.time(), **kw}))
    tmp.replace(root / "status.json")


def collect(items: list[dict], where: dict[str, Path], out: Path, sizes: dict, final: bool) -> list[str]:
    """Move clips that are finished: readable, and not growing since the last look."""
    got = []
    for it in items:
        p = where[it["id"]]
        if not p.exists():
            continue
        size = p.stat().st_size
        steady = final or sizes.get(it["id"]) == size
        sizes[it["id"]] = size
        if steady and complete(p):
            dst = out / f"{it['id']}.mp4"
            p.replace(dst)
            (out / f"{it['id']}.json").write_text(json.dumps(
                {"hash": it["hash"], "sha256": hashlib.sha256(dst.read_bytes()).hexdigest(), "at": time.time()}))
            got.append(it["id"])
    return got


def main(root: Path, poll: float = 5.0) -> int:
    mib = vram()
    guard(mib)
    job = json.loads((root / "job.json").read_text())
    out, raw = root / "out", root / "raw"
    out.mkdir(exist_ok=True)
    raw.mkdir(exist_ok=True)
    todo = pending(job, out)
    t0 = time.time()
    if todo:
        cmd, where = command(job, todo, root, raw, mib)
        env = {**os.environ, "PYTHONPATH": str(WORK / "repo"), "USE_CHANNELS_LAST_3D": "1", "PYTHONUNBUFFERED": "1"}
        p = subprocess.Popen(cmd, cwd=raw if job["engine"] == "liveact" else WORK / "repo", env=env)
        sizes: dict = {}
        while True:
            rc = p.poll()
            for i in collect(todo, where, out, sizes, rc is not None):
                print(f"SHOT DONE {i} at {time.time() - t0:.0f} s", flush=True)
            left = [i["id"] for i in pending(job, out)]
            status(root, state="running", left=left, seconds=time.time() - t0)
            if rc is not None:
                break
            time.sleep(poll)
    left = [i["id"] for i in pending(job, out)]
    status(root, state="failed" if left else "done", left=left, seconds=time.time() - t0, vram=mib)
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
