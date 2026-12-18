"""1-minute Gandhi video, step 2: six talking shots over the approved v2 conversation (lines c01-c06).

prep      cut conversation.wav into one audio window per shot (cuts in the middle of each gap);
          frames: Nithya medium = owner's anchor_in_seat.png, Nithya close = a crop of it around her
          face, Gandhi medium/close = the picked Qwen composites (frames/picks.json); all 1280x720.
gpu       InfiniteTalk 720p + Real-ESRGAN x1.5 (one job, pod encounter-gpu); the pod always stops.
assemble  each clip goes back over its own still (difference matte inside a region around the person,
          so the window and bridge never move), colour-matched, 25 fps, light grain; cut together on the
          conversation audio -> data/review/gandhi_video_v2/gandhi_1min.mp4 (1920x1080).

Run: python scripts/m7_gandhi_video.py [prep|gpu|assemble|all]
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
V = ROOT / "data/review/gandhi_video_v2"
CONV = ROOT / "data/review/gandhi_conv_v2"
NITHYA = ROOT / "data/review/studio_room_v2/selected/anchor_in_seat.png"
JOB_ID = "gandhi-video-v2-talking"
GPUS = ["NVIDIA L40S", "NVIDIA RTX A6000", "NVIDIA A40", "NVIDIA RTX 6000 Ada Generation",
        "NVIDIA A100 80GB PCIe", "NVIDIA A100-SXM4-80GB"]
W, H, FPS = 1280, 720, 25
SHOTS = [  # (shot id, line id, frame key)
    ("sh1", "c01", "nithya_medium"), ("sh2", "c02", "gandhi_medium"), ("sh3", "c03", "nithya_close"),
    ("sh4", "c04", "gandhi_close"), ("sh5", "c05", "nithya_medium"), ("sh6", "c06", "gandhi_medium")]
PROMPT = {
    "nithya": ("A woman in a teal silk saree talking warmly on a podcast, looking screen-right at her guest, "
               "subtle natural head movement, natural blinking, small hand gestures, photoreal, studio light"),
    "gandhi": ("An elderly Indian man with round spectacles and a white khadi shawl speaking slowly and gently on a "
               "podcast, looking screen-left at the host, calm small head movements, natural blinking, photoreal"),
}
TAIL = 0.8  # seconds after the last line
# TEST=1: only the c05 question + c06 answer (~14 s) on the cheaper 48 GB cards (owner 2026-12-17:
# prove InfiniteTalk on 10-15 s before the full minute).
import os  # noqa: E402
TEST = os.environ.get("TEST") == "1"
if TEST:
    JOB_ID = "gandhi-video-v2-test"
    GPUS = GPUS + ["NVIDIA H100 PCIe", "NVIDIA H100 80GB HBM3"]  # no 4090: its pod RAM limit kills the 14B load (exit -9)
OUT = "gandhi_test_14s.mp4" if TEST else "gandhi_1min.mp4"
# 480p + x2.25 upscale: the owner-approved look of the 14 s test (2026-12-18); 720p is ~3x slower
LOWRES = TEST or os.environ.get("RES") == "480p"


def selected(wins):
    return [w for w in wins if w[0] in ("sh5", "sh6")] if TEST else wins


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def face_box(img: np.ndarray) -> tuple[int, int, int, int]:
    import face_recognition as fr  # noqa: PLC0415
    locs = fr.face_locations(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    if not locs:
        raise SystemExit("no face found")
    t, r, b, l = max(locs, key=lambda x: (x[2] - x[0]) * (x[1] - x[3]))
    return l, t, r, b


def windows() -> list[tuple[str, str, float, float]]:
    t = {x["line_id"]: x for x in json.loads((CONV / "timings.json").read_text())}
    ids = [lid for _, lid, _ in SHOTS]
    out, start = [], 0.0
    for i, (sid, lid, key) in enumerate(SHOTS):
        end = t[lid]["end"] + TAIL if i == len(SHOTS) - 1 else (t[lid]["end"] + t[ids[i + 1]]["start"]) / 2
        out.append((sid, key, round(start, 3), round(end, 3)))
        start = end
    return out


def prep() -> None:
    (V / "in").mkdir(parents=True, exist_ok=True)
    nit = cv2.imread(str(NITHYA))
    cv2.imwrite(str(V / "in/nithya_medium.png"), cv2.resize(nit, (W, H), interpolation=cv2.INTER_AREA))
    l, t, r, b = face_box(nit)
    fw = r - l
    cw = int(fw * 4.6)
    ch = int(cw * 9 / 16)
    cx = (l + r) // 2 + int(0.35 * fw)  # a little lead room on the side she looks to
    x0 = max(0, min(nit.shape[1] - cw, cx - cw // 2))
    y0 = max(0, min(nit.shape[0] - ch, t - int(0.9 * (b - t))))
    cv2.imwrite(str(V / "in/nithya_close.png"),
                cv2.resize(nit[y0:y0 + ch, x0:x0 + cw], (W, H), interpolation=cv2.INTER_LANCZOS4))
    picks = json.loads((V / "frames/picks.json").read_text())
    for key, name in (("gandhi_medium", picks["A2_guest_medium"]), ("gandhi_close", picks["A2_guest_close"])):
        img = cv2.imread(str(V / "frames" / name))
        cv2.imwrite(str(V / f"in/{key}.png"), cv2.resize(img, (W, H), interpolation=cv2.INTER_AREA))
    for sid, key, s, e in windows():
        ff("-i", str(CONV / "conversation.wav"), "-ss", str(s), "-to", str(e), "-ac", "1", "-ar", "16000",
           str(V / f"in/{sid}.wav"))
        print(sid, key, s, e, round(e - s, 2), "s")
    s, e = 0.0, windows()[-1][3]
    ff("-i", str(CONV / "conversation.wav"), "-ss", "0", "-to", str(e), "-ar", "48000", str(V / "audio_1min.wav"))
    print("audio", e, "s")


def gpu() -> None:
    from navura_core.cost_ledger import CostLedger
    from navura_core.db import connect_shared
    from navura_core.events import EventLog
    from navura_core.gpu_bridge import GpuBridge, load_job
    from navura_core.gpu_bridge.runpod_provider import RunPodProvider
    from navura_core.security import load_env
    from verticals.encounter.stages.gpu import Item, build_job, estimate_usd

    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    ledger = CostLedger(log, cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3)))
    wins = [w for w in selected(windows()) if not (V / f"gpu_out/{w[0]}.mp4").exists()]  # keep finished shots
    print("shots to make:", [w[0] for w in wins])
    items = [Item(sid, "talking", [V / f"in/{key}.png", V / f"in/{sid}.wav"], f"{sid}.mp4", resolution="480p" if LOWRES else "1080p",
                  seed=42, params={"prompt": PROMPT[key.split("_")[0]], "sample_steps": 40, "lora": "lightx2v", "upscale": True,
                                   "outscale": 2.25 if LOWRES else 1.5, "low_vram": "auto"})
             for sid, key, _, _ in wins]
    secs = sum(e - s for _, _, s, e in wins)
    est = estimate_usd(items, seconds_of_video=secs)
    print(f"{secs:.1f} s of video, estimate ${est:.2f}, cap ${ledger.cap_usd}, spent today ${ledger.spend_today():.2f}")
    rel = build_job(ROOT, "gandhi-video-v2", JOB_ID, items)
    job = load_job(ROOT / rel, estimate_usd=est)
    prov = RunPodProvider.from_env(env, pod_name="encounter-gpu")
    prov.gpu_types = GPUS
    if os.environ.get("VOLUME_ID"):  # second weights volume in another datacenter (EU-RO-1 had no GPUs)
        prov.volume = os.environ["VOLUME_ID"]
        prov.gpu_types = os.environ.get("GPU_LIST", "").split(",") or GPUS
    if os.environ.get("GPU_COUNT"):  # more pod RAM (the 14B load needs > 50 GB)
        prov.gpu_count = int(os.environ["GPU_COUNT"])
        prov.pod_name = f"encounter-gpu-x{prov.gpu_count}"
    prov.min_memory_gb = int(os.environ.get("MIN_RAM_GB", "1"))
    first = os.environ.get("FIRST_SETUP") == "1"  # empty volume: installs + ~100 GB of weights first
    res = GpuBridge(log, [prov], ledger, timeout_s=(3 if first else 2 if TEST else 5) * 3600, poll_s=30,
                    stall_s=3600 if first else 1800).run_job(job, V / "gpu_out",
                                                                                correlation_id="gandhi-video")
    print("gpu:", res.gpu_seconds, "s", res.usd, "$")


def read_frames(path: Path, w: int, h: int):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={FPS},scale={w}:{h}",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    n = w * h * 3
    while True:
        buf = p.stdout.read(n)
        if len(buf) < n:
            break
        yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    p.wait()


def lock_background(gen: Path, still: Path, out: Path, n_frames: int) -> None:
    """Person from the generated clip, everything else from the still (spec §21.2)."""
    ow, oh = 1920, 1080
    plate = cv2.resize(cv2.imread(str(still)), (ow, oh), interpolation=cv2.INTER_LANCZOS4)
    l, t, r, b = face_box(plate)
    fw, fh = r - l, b - t
    roi = np.zeros((oh, ow), np.float32)  # head + shoulders + torso + hands, generous
    cv2.rectangle(roi, (max(0, l - int(2.2 * fw)), max(0, t - int(0.9 * fh))),
                  (min(ow, r + int(2.2 * fw)), oh), 1.0, -1)
    roi = cv2.GaussianBlur(roi, (0, 0), ow / 60)
    w = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{ow}x{oh}",
                          "-r", str(FPS), "-i", "-", "-vf", "noise=alls=4:allf=t", "-c:v", "libx264", "-crf", "17",
                          "-preset", "slow", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    ema, last, k = None, None, 0
    # InfiniteTalk centre-crops the 16:9 frame to its own bucket (480p: 2:1, e.g. 2016x1008 after x2.25), so
    # put the clip back where it came from on the plate instead of stretching it (2026-12-18: ghosted chair).
    gw, gh = (int(x) for x in subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0", str(gen)], capture_output=True, text=True, check=True).stdout.strip().split(","))
    fh = round(ow * gh / gw / 2) * 2
    y0 = (oh - fh) // 2
    for g in read_frames(gen, ow, fh):
        f = plate.copy()
        f[y0:y0 + fh] = g
        diff = cv2.GaussianBlur(np.abs(f.astype(np.int16) - plate.astype(np.int16)).max(2).astype(np.float32),
                                (0, 0), 3)
        m = cv2.GaussianBlur(cv2.dilate(np.clip((diff - 10) / 14, 0, 1), np.ones((15, 15), np.uint8)), (0, 0), 6)
        m = m * roi
        ema = m if ema is None else 0.6 * ema + 0.4 * m
        a = ema[..., None]
        last = (f.astype(np.float32) * a + plate.astype(np.float32) * (1 - a)).astype(np.uint8)
        w.stdin.write(last.tobytes())
        k += 1
    while k < n_frames and last is not None:  # pad to the exact audio length
        w.stdin.write(last.tobytes())
        k += 1
    w.stdin.close()
    w.wait()


def assemble() -> None:
    parts = []
    wins = selected(windows())
    for sid, key, s, e in wins:
        n = round((e - s) * FPS)
        out = V / f"locked/{sid}.mp4"
        out.parent.mkdir(exist_ok=True)
        lock_background(V / f"gpu_out/{sid}.mp4", V / f"in/{key}.png", out, n)
        parts.append(out)
        print("locked", sid, n, "frames")
    lst = V / "locked/list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts))
    a0 = wins[0][2]
    ff("-f", "concat", "-safe", "0", "-i", str(lst), "-ss", str(a0), "-i", str(V / "audio_1min.wav"),
       "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", str(V / OUT))
    print("wrote", V / OUT)


if __name__ == "__main__":
    step = sys.argv[1] if len(sys.argv) > 1 else "all"
    for name, fn in (("prep", prep), ("gpu", gpu), ("assemble", assemble)):
        if step in (name, "all"):
            fn()
