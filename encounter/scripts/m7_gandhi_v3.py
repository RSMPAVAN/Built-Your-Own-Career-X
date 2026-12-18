"""Gandhi podcast minute, realism v3 (docs/plans/m7_realism_v3.md; owner 2026-12-18: "make it a realistic
podcast, don't compromise, ok to experiment").

What changed from v2:
- Only the person is generated: a tight crop (head to hands) at the model's own bucket size, so faces come
  out at near-native detail. No Real-ESRGAN (painterly, "anime") on people.
- The clip goes back into its crop on the full 1080p still with a wide feather and a colour match to the
  plate, so all head, shoulder, hand and cloth motion survives (v2's difference matte kept only the mouth).
- Living window (moving bridge traffic, water shimmer) outside the crop; one grade for the whole piece
  (less saturation, gentle contrast, halation, grain).
- Reaction cutaways (listening clips from silent audio) and J/L cuts in the edit.
- Face lock QA: face distance on every 25th frame against the locked reference.

Phases:
  ab        6 s of Gandhi (c02 start) in two settings, A = 480 bucket 8 steps, B = 720 bucket 8 steps
  frames    pick the v3 stills (face_report.json) -> data/review/gandhi_video_v3/picks.json
  gpu       all talking + listening clips for the minute
  assemble  the cut -> data/review/gandhi_video_v3/gandhi_1min_v3.mp4
Env: VOLUME_ID (Montreal), GPU_COUNT=2 + GPU_LIST for 2x 48 GB pods; RES=480p|720p for gpu.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import wave
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from navura_core.media.living_window import LivingWindow  # noqa: E402

V2 = ROOT / "data/review/gandhi_video_v2"
V = ROOT / "data/review/gandhi_video_v3"
CONV = ROOT / "data/review/gandhi_conv_v2"
REFS = {"gandhi": [ROOT / "data/review/gandhi_video/refs/gandhi_studio_1931_a.jpg",
                   ROOT / "data/review/gandhi_video/refs/gandhi_studio_1931_b.jpg"],
        "nithya": [ROOT / "data/review/studio_room_v2/selected/anchor_in_seat.png"]}
OW, OH, FPS = 1920, 1080, 25
PROMPT = {
    "gandhi": ("A real elderly Indian man with round wire spectacles and a white khadi shawl talking in a podcast "
               "studio, looking screen-left at the host, natural expressive face: eyebrows, cheeks and eyes move "
               "as he speaks, small nods and head turns, gentle hand gestures, leaning in, breathing, natural "
               "blinking. Documentary camera, real skin texture, photoreal, not animated."),
    "nithya": ("A real Indian woman podcast host talking warmly with her guest, looking screen-right, natural "
               "expressive face, small nods, light hand gestures, breathing, natural blinking. Documentary "
               "camera, real skin texture, photoreal, not animated."),
    # LongCat distilled runs at guidance 1.0 (prompt is conditioning only): lead with gaze, it drifted to camera
    "gandhi_lc": ("He is in conversation with a host who sits off-camera to the left. He keeps his face and eyes "
                  "turned to his right toward the host the whole time and never looks into the camera. A real "
                  "elderly Indian man with round wire spectacles and a white khadi shawl, speaking calmly with "
                  "moderate mouth movement, small nods, eyebrows and cheeks moving, an occasional gentle hand "
                  "gesture, breathing, natural blinking. Documentary podcast footage, real skin texture."),
    # owner 2026-12-18 on C2: "too much hand gesture ... create according to their age"; more realism
    "gandhi_lc2": ("He is in conversation with a host who sits off-camera to the left. He keeps his face and eyes "
                   "turned to his right toward the host the whole time and never looks into the camera. A real "
                   "78-year-old Indian man with round wire spectacles and a white khadi shawl. He moves like a man "
                   "of his age: slow and economical, both hands stay resting on the desk, at most a slight lift of "
                   "one hand, slow small nods, a calm face with gentle eyebrow and cheek movement, moderate mouth "
                   "movement, breathing, natural blinking. Shot on a cinema camera with a 50 mm lens: natural matte "
                   "skin with pores and wrinkles, soft practical light, documentary podcast footage."),
    "nithya_lc": ("She is in conversation with a guest who sits off-camera to the right. She keeps her face and "
                  "eyes turned toward the guest on the right side of the frame and never looks into the camera. "
                  "A real Indian woman in her thirties, a professional podcast host in a charcoal blazer, speaking "
                  "warmly and clearly with natural mouth movement, small nods, hands mostly resting on the desk "
                  "with a light hand movement now and then, breathing, natural blinking. Shot on a cinema camera "
                  "with a 50 mm lens: natural skin with pores, no makeup sheen, soft practical light, documentary "
                  "podcast footage."),
    "nithya_listen_lc": ("She is listening to a guest who sits off-camera to the right. She keeps her face and eyes "
                         "on the guest on the right side of the frame and never looks into the camera. Mouth closed, "
                         "small slow nods, a faint attentive smile, hands resting on the desk, breathing, natural "
                         "blinking. A real Indian woman podcast host in a charcoal blazer. Shot on a cinema camera "
                         "with a 50 mm lens: natural skin, soft practical light, documentary podcast footage."),
    "listen": ("Listening attentively to the other person, mouth closed, small nods, a faint smile, natural "
               "blinking, slight breathing, eyes on the speaker. Photoreal, not animated."),
}
VARIANTS = {"A": {"res": "480p", "lora_steps": 8, "lora_scale": 0.8, "audio_guide": 3.0},
            "B": {"res": "720p", "lora_steps": 8, "lora_scale": 0.8, "audio_guide": 3.0}}


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def face_box(img: np.ndarray) -> tuple[int, int, int, int]:
    import face_recognition as fr  # noqa: PLC0415
    locs = fr.face_locations(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    if not locs:
        raise SystemExit("no face found")
    t, r, b, l = max(locs, key=lambda x: (x[2] - x[0]) * (x[1] - x[3]))
    return l, t, r, b


def crop_box(img: np.ndarray, hw: float = 1.0) -> tuple[int, int, int, int]:
    """Head-to-hands box with height/width = hw (1.0 -> the model's square bucket), inside the frame."""
    H, W = img.shape[:2]
    l, t, r, b = face_box(img)
    fh = b - t
    top = max(0, t - int(1.1 * fh))
    h = min(H - top, int(7.2 * fh))
    w = min(W, int(h / hw))
    h = int(w * hw)
    cx = (l + r) // 2
    x0 = max(0, min(W - w, cx - w // 2))
    return x0, top, x0 + w, top + h


def still(path: Path) -> np.ndarray:
    return cv2.resize(cv2.imread(str(path)), (OW, OH), interpolation=cv2.INTER_LANCZOS4)


WINDOWS = {"gandhi": (0, 0, 705, 660), "nithya": (1240, 0, 1920, 690),
           "two": (720, 0, 1160, 600), "cut": (600, 0, 1320, 600)}  # two-shot: the bridge deck between the two heads only


def window_box(key: str, crop: tuple[int, int, int, int]) -> tuple[int, int, int, int] | None:
    """The plate's window, minus the person's crop (traffic never runs behind a generated person)."""
    win = WINDOWS[key]
    x0, y0, x1, y1 = win
    if crop[0] < x1 and crop[2] > x0:
        x1 = min(x1, crop[0]) if x0 == 0 else x1
        x0 = max(x0, crop[2]) if x0 > 0 else x0
    return (x0, y0, x1, y1) if x1 - x0 > 120 else None


def silence(path: Path, seconds: float) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        rng = np.random.default_rng(1)
        w.writeframes((rng.normal(0, 18, int(16000 * seconds))).astype(np.int16).tobytes())  # room-tone hiss
    ff("-i", str(path), "-ar", "48000", "-c:a", "pcm_s24le", str(hq(path)))


def cut_audio(start: float, end: float, out: Path) -> None:
    """Two cuts of the line: 16 kHz mono for the talking model, and the original 48 kHz / 24-bit master for
    the final mix (owner 2026-12-18: the 16 kHz cut in the render made Nithya's voice dull and distorted)."""
    src = str(CONV / "conversation.wav")
    ff("-i", src, "-ss", f"{start}", "-to", f"{end}", "-ac", "1", "-ar", "16000", str(out))
    ff("-i", src, "-ss", f"{start}", "-to", f"{end}", "-c:a", "pcm_s24le", str(hq(out)))


def hq(wav: Path) -> Path:
    return wav.with_suffix(".hq.wav")


# ---- GPU -----------------------------------------------------------------------------------------------

def run_gpu(job_id: str, items: list, timeout_h: float) -> None:
    from navura_core.cost_ledger import CostLedger
    from navura_core.db import connect_shared
    from navura_core.events import EventLog
    from navura_core.gpu_bridge import GpuBridge, load_job
    from navura_core.gpu_bridge.runpod_provider import RunPodProvider
    from navura_core.security import load_env
    from verticals.encounter.stages.gpu import build_job, estimate_usd

    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    ledger = CostLedger(log, cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3)))
    items = [it for it in items if not (V / "gpu_out" / it.out_name).exists()]
    if not items:
        return
    rel = build_job(ROOT, "gandhi-video-v3", job_id, items)
    job = load_job(ROOT / rel, estimate_usd=estimate_usd(items))
    prov = RunPodProvider.from_env(env, pod_name="encounter-gpu")
    prov.volume = os.environ.get("VOLUME_ID") or sys.exit("VOLUME_ID not set: both weight volumes were deleted 2026-12-18; create one, then run setup")
    prov.gpu_types = os.environ.get("GPU_LIST", "NVIDIA A40,NVIDIA RTX A6000,NVIDIA L40S").split(",")
    prov.gpu_count = int(os.environ.get("GPU_COUNT", "2"))
    prov.pod_name = os.environ.get("POD_NAME", f"encounter-gpu-x{prov.gpu_count}")
    res = GpuBridge(log, [prov], ledger, timeout_s=timeout_h * 3600, poll_s=30, stall_s=int(os.environ.get("STALL_S", "2700"))).run_job(
        job, V / "gpu_out", correlation_id="gandhi-v3")
    print("gpu:", round(res.gpu_seconds), "s", res.usd, "$")


def talk_item(sid: str, frame: Path, wav: Path, who: str, var: dict, prompt_key: str | None = None):
    from verticals.encounter.stages.gpu import Item
    return Item(sid, "talking", [frame, wav], f"{sid}.mp4", resolution=var["res"], seed=42,
                params={"prompt": PROMPT[prompt_key or who], "lora": "lightx2v", "lora_steps": var["lora_steps"],
                        "lora_scale": var["lora_scale"], "audio_guide": var["audio_guide"], "upscale": False,
                        "low_vram": "auto"})


def prep_crop(src: Path, name: str, hw: float = 1.0) -> tuple[Path, tuple[int, int, int, int]]:
    img = still(src)
    box = crop_box(img, hw)
    x0, y0, x1, y1 = box
    out = V / "in" / f"{name}_crop.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), img[y0:y1, x0:x1])
    (V / "in" / f"{name}_crop.json").write_text(json.dumps({"src": str(src), "box": box}))
    return out, box


def ab() -> None:
    t = {x["line_id"]: x for x in json.loads((CONV / "timings.json").read_text())}
    s = t["c02"]["start"] - 0.2
    wav = V / "in/ab_gandhi.wav"
    wav.parent.mkdir(parents=True, exist_ok=True)
    cut_audio(s, s + 6.0, wav)
    src = V / "frames/gandhi_medium_gesture.png"
    if not src.exists():
        src = V2 / "frames/A2_guest_medium_s7.png"
    crop, _ = prep_crop(src, "ab_gandhi")
    for k, var in VARIANTS.items():  # one resolution per job (§21.2 manifest rule)
        if k not in os.environ.get("AB_ONLY", "AB"):
            continue
        run_gpu(f"gandhi-v3-ab-{k}", [talk_item(f"ab_{k}", crop, wav, "gandhi", var)], 2.5)
    if os.environ.get("AB_C", "1") == "1":  # C: LongCat-Video-Avatar 1.6 at 1280x768 (crop at its aspect)
        crop_c, _ = prep_crop(src, "ab_gandhi_c", hw=768 / 1280)
        from verticals.encounter.stages.gpu import Item
        tag = os.environ.get("C_TAG", "C")
        run_gpu(f"gandhi-v3-ab-{tag}", [Item(f"ab_{tag}", "avatar", [crop_c, wav], f"ab_{tag}.mp4", resolution="720p",
                                            seed=42, params={"prompt": PROMPT[os.environ.get("C_PROMPT", "gandhi")]})],
                2.5)
    for k in [*VARIANTS, os.environ.get("C_TAG", "C")]:
        clip = V / f"gpu_out/ab_{k}.mp4"
        if clip.exists():
            render([(clip, "ab_gandhi" if k in VARIANTS else "ab_gandhi_c", "gandhi", 0.0, 6.0)], V / f"ab_{k}.mp4", audio=(wav, 0.0))
            print("wrote", V / f"ab_{k}.mp4", qa(V / f"ab_{k}.mp4", "gandhi"))


# ---- compositing ---------------------------------------------------------------------------------------

def read_frames(path: Path, w: int, h: int):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={FPS},scale={w}:{h}:flags=lanczos",
                          "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    n = w * h * 3
    while True:
        buf = p.stdout.read(n)
        if len(buf) < n:
            break
        yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    p.wait()


def colour_match(gen0: np.ndarray, plate_crop: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-channel gain/offset that maps the clip's border ring onto the plate's (light continuity)."""
    m = np.zeros(gen0.shape[:2], bool)
    k = max(12, gen0.shape[0] // 14)
    m[:k], m[-k:], m[:, :k], m[:, -k:] = True, True, True, True
    g, p = gen0[m].astype(np.float32), plate_crop[m].astype(np.float32)
    gain = np.clip(p.std(0) / np.maximum(g.std(0), 1), 0.85, 1.15)
    off = p.mean(0) - g.mean(0) * gain
    return gain, off


def grade(img: np.ndarray) -> np.ndarray:
    """One look for the whole piece (owner 2026-12-18: 'still anime'): neon compressed, film tone, roll-off."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    sat = hsv[..., 1] / 255
    hsv[..., 1] = np.where(sat > 0.5, 0.5 + (sat - 0.5) * 0.5, sat) * 0.9 * 255  # tame LED neon
    f = cv2.cvtColor(hsv.astype(np.uint8), cv2.COLOR_HSV2BGR).astype(np.float32) / 255
    f = 0.012 + f * 0.985                                   # film base, blacks not crushed
    f = f / (1 + 0.25 * f) * 1.25                           # highlight roll-off
    f = f + 0.08 * (f - 0.5) * (1 - np.abs(2 * f - 1))      # gentle contrast
    H, W = f.shape[:2]
    yy, xx = np.mgrid[:H, :W]
    f *= (1 - 0.18 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2))[..., None]
    b, g, r = cv2.split(np.clip(f, 0, 1))
    sc = 1.0015                                             # lateral chromatic aberration
    r = cv2.warpAffine(r, np.float32([[sc, 0, (1 - sc) * W / 2], [0, sc, (1 - sc) * H / 2]]), (W, H),
                       borderMode=cv2.BORDER_REFLECT)
    return (cv2.merge([b, g, r]) * 255).astype(np.uint8)


def _disc(r: int) -> np.ndarray:
    k = np.zeros((2 * r + 1, 2 * r + 1), np.float32)
    cv2.circle(k, (r, r), r, 1, -1)
    return k / k.sum()


def focus_map(base: np.ndarray, who: str) -> tuple[np.ndarray, np.ndarray]:
    """(near, far) weights for a real lens at ~f/2: the person, chair and desk sharp; the back wall a little
    soft; the window (city, bridge) well out of focus. The person matte comes from the still (rembg)."""
    from rembg import new_session, remove  # noqa: PLC0415
    H, W = base.shape[:2]
    small = cv2.cvtColor(cv2.resize(base, (W // 2, H // 2)), cv2.COLOR_BGR2RGB)
    m = np.array(remove(small, session=new_session("u2net_human_seg"), only_mask=True))
    m = cv2.resize(m, (W, H)) > 127
    near = cv2.dilate(m.astype(np.uint8), np.ones((161, 161), np.uint8)).astype(np.float32)
    near[int(H * 0.62):, :] = 1
    near = cv2.GaussianBlur(near, (0, 0), 40)[..., None]
    x0, y0, x1, y1 = {"gandhi": (0, 0, 720, 700), "nithya": (1220, 0, 1920, 700),
                      "two": (400, 0, 1520, 560), "cut": (490, 0, 1480, 680)}.get(who, (0, 0, 0, 0))
    far = np.zeros((H, W), np.float32)
    far[y0:y1, x0:x1] = 1
    return near, cv2.GaussianBlur(far, (0, 0), 25)[..., None]


def lens(img: np.ndarray, near: np.ndarray, far: np.ndarray) -> np.ndarray:
    lin = (img.astype(np.float32) / 255) ** 2.2             # blur in linear light: practicals bloom like bokeh
    mid = np.maximum(cv2.filter2D(lin, -1, _disc(6)), 0) ** (1 / 2.2)
    deep = np.maximum(cv2.filter2D(lin, -1, _disc(9)), 0) ** (1 / 2.2)
    f = img.astype(np.float32) / 255
    bg = mid * (1 - far) + deep * far
    return (np.clip(f * near + bg * (1 - near), 0, 1) * 255).astype(np.uint8)


def shot_frames(clip: Path, name: str, who: str, t0: float, t1: float):
    """Frames of one shot: generated person in its crop over the still, living window, graded."""
    meta = json.loads((V / "in" / f"{name}_crop.json").read_text())
    base = still(Path(meta["src"]))
    x0, y0, x1, y1 = meta["box"]
    cw, ch = x1 - x0, y1 - y0
    wb = window_box(who, (x0, y0, x1, y1))
    win = WINDOWS[who]
    cover = wb is None or (wb[2] - wb[0]) < (win[2] - win[0]) * 0.8  # the crop hides most of the window
    if cover:  # traffic is laid over the generated frame instead: window rows above the desk, person kept
        wb = (win[0], win[1], win[2], min(win[3], 600))
    lw = LivingWindow(base, wb, seed=hash(who) % 1000)
    feather = np.zeros((ch, cw), np.float32)
    e = max(24, cw // 16)
    l_, t_, r_, b_ = (0 if x0 == 0 else e), (0 if y0 == 0 else e), (0 if x1 == OW else e), (0 if y1 == OH else e)
    feather[t_:ch - b_, l_:cw - r_] = 1.0  # no fade on sides that touch the frame edge
    feather = cv2.GaussianBlur(feather, (0, 0), e / 2.5)[..., None]
    near, far = focus_map(base, who)
    wmask = None
    if cover:
        wmask = np.zeros((OH, OW), np.float32)
        wmask[wb[1]:wb[3], wb[0]:wb[2]] = 1
        wmask = cv2.GaussianBlur(wmask, (0, 0), 18) * (1 - np.clip(near[..., 0] * 1.6, 0, 1))  # never over him
        wmask = wmask[..., None]
    gain = off = None
    n0, n1 = round(t0 * FPS), round(t1 * FPS)
    last = None
    for i, g in enumerate(read_frames(clip, cw, ch)):
        if i < n0:
            continue
        if i >= n1:
            break
        if gain is None:
            gain, off = colour_match(g, base[y0:y1, x0:x1])
        g = np.clip(g.astype(np.float32) * gain + off, 0, 255)
        live = lw.frame(i)
        f = base.copy() if cover else live
        roi = f[y0:y1, x0:x1].astype(np.float32)
        f[y0:y1, x0:x1] = (g * feather + roi * (1 - feather)).astype(np.uint8)
        if cover:
            f = (f.astype(np.float32) * (1 - wmask) + live.astype(np.float32) * wmask).astype(np.uint8)
        last = grade(lens(f, near, far))
        yield last
    while last is not None and i < n1 - 1:  # pad to the exact length
        i += 1
        yield last


def wide_frames(src: Path, who: str, t0: float, t1: float, push: float = 0.035):
    """A still wide shot made alive: moving bridge traffic, lens, a slow camera push-in, the one grade."""
    base = still(src)
    lw = LivingWindow(base, WINDOWS[who], seed=11)
    near, far = focus_map(base, who)
    n = round((t1 - t0) * FPS)
    for i in range(n):
        f = lens(lw.frame(i), near, far)
        z = 1 + push * i / max(1, n - 1)
        M = np.float32([[z, 0, (1 - z) * OW / 2], [0, z, (1 - z) * OH * 0.45]])
        yield grade(cv2.warpAffine(f, M, (OW, OH), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT))


def render(parts: list[tuple[Path, str, str, float, float]], out: Path, audio: tuple[Path, float]) -> None:
    """parts: (clip, crop name, who, t0, t1) in order; audio: (wav, start offset)."""
    tmp = out.with_suffix(".video.mp4")
    w = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OW}x{OH}",
                          "-r", str(FPS), "-i", "-", "-vf", "noise=c0s=6:c0f=t+u:c1s=2:c2s=2", "-c:v", "libx264", "-crf", "16",
                          "-preset", "slow", "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE)
    for clip, name, who, t0, t1 in parts:
        frames = wide_frames(Path(name), who, t0, t1) if clip is None else shot_frames(clip, name, who, t0, t1)
        for f in frames:
            w.stdin.write(f.tobytes())
    w.stdin.close()
    w.wait()
    wav, a0 = audio
    if not hq(wav).exists():
        raise SystemExit(f"no full-quality cut for {wav.name}: never mux the 16 kHz model input")
    ff("-i", str(tmp), "-ss", f"{a0}", "-i", str(hq(wav)), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
       "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", str(out))
    tmp.unlink()


def speaker_on_screen(video: Path, spans: list[tuple[float, float, str]], step: float = 0.5) -> list[str]:
    """The check I lacked (owner 2026-12-18): every `step` s, the person whose voice plays must be on screen.
    spans: (start, end, who) of the cut. Returns problems; empty list = no gaps."""
    import face_recognition as fr  # noqa: PLC0415
    from navura_core.media.image_check import face_distance
    probs = []
    every = max(1, round(step * FPS))
    for k, f in enumerate(read_frames(video, OW, OH)):
        if k % every:
            continue
        t = k / FPS
        who = next((w for a, b, w in spans if a <= t < b), None)
        if who is None:
            continue
        faces = fr.face_locations(cv2.cvtColor(cv2.resize(f, (960, 540)), cv2.COLOR_BGR2RGB), number_of_times_to_upsample=2)
        if not faces:
            probs.append(f"{t:5.1f}s {who} speaking, no face on screen")
            continue
        d = face_distance(f, REFS[who])
        if d is None or d > 0.6:
            probs.append(f"{t:5.1f}s {who} speaking, face on screen is not a clear match ({d})")
    return probs


def qa(video: Path, who: str) -> dict:
    from navura_core.media.image_check import face_distance
    ds = []
    for k, f in enumerate(read_frames(video, OW, OH)):
        if k % 25 == 0:
            d = face_distance(f, REFS[who])
            ds.append(None if d is None else round(d, 3))
    ok = [d for d in ds if d is not None]
    return {"frames_checked": len(ds), "faces_found": len(ok), "worst": max(ok) if ok else None,
            "pass": bool(ok) and max(ok) <= 0.6}


def singles() -> None:
    """One single shot per person on LongCat (owner 2026-12-18): Gandhi calm (hands-resting frame, age-true
    movement), Nithya in the blazer look. Same 6 s of c02 for Gandhi so it compares with C2."""
    from verticals.encounter.stages.gpu import Item
    t = {x["line_id"]: x for x in json.loads((CONV / "timings.json").read_text())}
    wav_g = V / "in/ab_gandhi.wav"
    if not wav_g.exists():
        cut_audio(t["c02"]["start"] - 0.2, t["c02"]["start"] + 5.8, wav_g)
    wav_n = V / "in/single_nithya.wav"
    cut_audio(t["c03"]["start"] - 0.2, t["c03"]["end"] + 0.3, wav_n)
    crop_g, _ = prep_crop(V / "frames/gandhi_medium_listen.png", "single_gandhi", hw=768 / 1280)
    crop_n, _ = prep_crop(V / "frames/anchor_blazer_ltn.png", "single_nithya", hw=768 / 1280)
    run_gpu("gandhi-v3-singles", [
        Item("single_gandhi", "avatar", [crop_g, wav_g], "single_gandhi.mp4", resolution="720p", seed=42,
             params={"prompt": PROMPT["gandhi_lc2"]}),
        Item("single_nithya", "avatar", [crop_n, wav_n], "single_nithya.mp4", resolution="720p", seed=42,
             params={"prompt": PROMPT["nithya_lc"]})], 2.5)
    for who, wav in (("gandhi", wav_g), ("nithya", wav_n)):
        clip = V / f"gpu_out/single_{who}.mp4"
        if clip.exists():
            with wave.open(str(wav)) as w:
                dur = w.getnframes() / w.getframerate()
            render([(clip, f"single_{who}", who, 0.0, dur)], V / f"single_{who}.mp4", audio=(wav, 0.0))
            print("wrote", V / f"single_{who}.mp4", qa(V / f"single_{who}.mp4", who))


def short30() -> None:
    """~32 s multi-shot cut (owner 2026-12-18): wide two-shot (J-cut into Nithya's c01), Nithya, Gandhi,
    Nithya listening (L-cut: his voice continues), Gandhi, Nithya c03. Reuses the two single shots."""
    from verticals.encounter.stages.gpu import Item
    t = {x["line_id"]: x for x in json.loads((CONV / "timings.json").read_text())}
    g0 = t["c02"]["start"] - 0.2                      # single_gandhi.mp4 starts here (6.0 s)
    n3 = t["c03"]["start"] - 0.2                      # single_nithya.mp4 starts here
    end = t["c03"]["end"] + 0.3
    cut = {"wide": 3.4, "g1": g0 + 6.0, "listen": g0 + 9.0}
    wav_n1, wav_g2 = V / "in/s30_nithya_c01.wav", V / "in/s30_gandhi_c02b.wav"
    cut_audio(cut["wide"] - 0.2, g0, wav_n1)
    cut_audio(cut["listen"] - 0.2, n3 + 0.1, wav_g2)
    one = os.environ.get("S30_ONE") == "1"  # budget fallback: Nithya's c01 as voice-over on the opener
    items = [
        Item("s30_nithya_c01", "avatar", [V / "in/single_nithya_crop.png", wav_n1], "s30_nithya_c01.mp4",
             resolution="720p", seed=42, params={"prompt": PROMPT["nithya_lc"]}),
        Item("s30_gandhi_c02b", "avatar", [V / "in/single_gandhi_crop.png", wav_g2], "s30_gandhi_c02b.mp4",
             resolution="720p", seed=7, params={"prompt": PROMPT["gandhi_lc2"]})]
    run_gpu("gandhi-v3-s30", items[1:] if one else items, 2.0)
    # budget (owner 2026-12-18): the reaction shot is a free cutaway to the window, his voice continues
    go = V / "gpu_out"
    opener = str(ROOT / "data/review/studio_room_v2/selected/window_cutaway.png")
    head = [(None, opener, "cut", 0.0, g0)] if one else [
        (None, opener, "cut", 0.0, cut["wide"]),
        (go / "s30_nithya_c01.mp4", "single_nithya", "nithya", 0.2, 0.2 + g0 - cut["wide"])]
    parts = [*head,
             (go / "single_gandhi.mp4", "single_gandhi", "gandhi", 0.0, 6.0),
             (None, str(ROOT / "data/review/studio_room_v2/selected/window_cutaway.png"), "cut", 0.0, 3.0),
             (go / "s30_gandhi_c02b.mp4", "single_gandhi", "gandhi", 0.2, 0.2 + n3 - cut["listen"]),
             (go / "single_nithya.mp4", "single_nithya", "nithya", 0.0, end - n3)]
    missing = [p[0].name for p in parts if p[0] is not None and not p[0].exists()]
    if missing:
        raise SystemExit(f"missing clips: {missing}")
    wav = V / "in/s30_full.wav"
    cut_audio(0.0, end, wav)
    out = V / "gandhi_30s_v3.mp4"
    render(parts, out, audio=(wav, 0.0))
    print("wrote", out, {who: qa(out, who) for who in ("gandhi", "nithya")})


def punch(frames, z: float, cx: float, cy: float):
    """Second-camera feel on the same take: a tighter frame around (cx, cy)."""
    M = np.float32([[z, 0, (1 - z) * cx], [0, z, (1 - z) * cy]])
    for f in frames:
        yield cv2.warpAffine(f, M, (OW, OH), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)


def lab_stats(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    room = img[: int(img.shape[0] * 0.4)]  # wall, lights, window: the set, not the clothes
    lab = cv2.cvtColor(room, cv2.COLOR_BGR2LAB).astype(np.float32).reshape(-1, 3)
    return lab.mean(0), lab.std(0)


def match_look(frames, target: tuple[np.ndarray, np.ndarray], amount=(0.5, 0.7, 0.7)):
    """One colour look across shots made from different source images (owner: 'multiple colour grades'):
    shift each shot's Lab mean/spread toward the reference shot's; stats from the shot's first frame."""
    k = None
    for f in frames:
        if k is None:
            m, sd = lab_stats(f)
            tm, tsd = target
            a = np.array(amount, np.float32)
            gain = 1 + a * (tsd / np.maximum(sd, 1) - 1)
            k = (m, gain, m + a * (tm - m))
        m, gain, newm = k
        lab = cv2.cvtColor(f, cv2.COLOR_BGR2LAB).astype(np.float32)
        lab = (lab - m) * gain + newm
        yield cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def short_free() -> None:
    """No-GPU re-cut (owner 2026-12-18: no empty frames, a person on screen whenever a voice plays).
    Only footage with matching lips: Gandhi's answer (medium, then a punch-in after a clean audio edit at
    two pauses), then Nithya's follow-up. c01 is dropped: there is no footage of her saying it."""
    t = {x["line_id"]: x for x in json.loads((CONV / "timings.json").read_text())}
    g0 = t["c02"]["start"] - 0.2
    n3 = t["c03"]["start"] - 0.2
    end = t["c03"]["end"] + 0.3
    p1, p2 = 13.68, 18.54                                  # measured pauses in his answer (10 ms energy)
    go = V / "gpu_out"
    a = V / "in/free_a.wav"
    b = V / "in/free_b.wav"
    cut_audio(g0, p1, a)
    cut_audio(p2, end, b)
    wav = V / "in/free_full.wav"
    ff("-i", str(hq(a)), "-i", str(hq(b)), "-filter_complex", "[0][1]acrossfade=d=0.03:c1=tri:c2=tri",
       "-c:a", "pcm_s24le", str(hq(wav)))
    ff("-i", str(hq(wav)), "-ac", "1", "-ar", "16000", str(wav))
    tmp = V / "gandhi_free.video.mp4"
    w = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OW}x{OH}",
                          "-r", str(FPS), "-i", "-", "-vf", "noise=c0s=6:c0f=t+u:c1s=2:c2s=2", "-c:v", "libx264",
                          "-crf", "16", "-preset", "slow", "-pix_fmt", "yuv420p", str(tmp)], stdin=subprocess.PIPE)
    c2b0 = g0 + 8.8                                        # s30_gandhi_c02b.mp4 audio starts here
    ref = next(shot_frames(go / "single_gandhi.mp4", "single_gandhi", "gandhi", 0.0, 0.04))
    target = lab_stats(ref)
    shots = [shot_frames(go / "single_gandhi.mp4", "single_gandhi", "gandhi", 0.0, p1 - g0),
             punch(shot_frames(go / "s30_gandhi_c02b.mp4", "single_gandhi", "gandhi", p2 - c2b0, n3 - c2b0),
                   1.15, 1100, 430),
             match_look(shot_frames(go / "single_nithya.mp4", "single_nithya", "nithya", 0.0, end - n3), target)]
    for sh in shots:
        for f in sh:
            w.stdin.write(f.tobytes())
    w.stdin.close()
    w.wait()
    out = V / "gandhi_clip_v3.mp4"
    ff("-i", str(tmp), "-i", str(hq(wav)), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
       "-ar", "48000", "-shortest", str(out))
    tmp.unlink()
    print("wrote", out)


if __name__ == "__main__":
    {"ab": ab, "singles": singles, "short30": short30, "short_free": short_free}[sys.argv[1] if len(sys.argv) > 1 else "ab"]()
