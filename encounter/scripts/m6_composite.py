"""M6 part B: put the generated talking crop back over the static A1_wide plate (spec §21.2).

No matting model yet (RVM / BiRefNet not approved; rembg weights pending): a difference matte.
Inside a feathered region around Nithya, a pixel comes from the generated frame only where it
differs from the plate; elsewhere the plate wins, so the window, bridge and props never move.
Then: colour match to the plate, 25 fps, light grain, audio muxed.

Writes data/review/m6/
  n01_close_1080p.mp4  the generated crop, colour-matched (a medium close-up)
  n01_wide_1080p.mp4   the full A1_wide plate with her composited (locked background)

Run: python scripts/m6_composite.py [--gen data/review/m6/gpu_out/n01.mp4]
"""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
M = ROOT / "data/review/m6"
PLATE = ROOT / "library/wardrobe/teal_silk_saree/angles/A1_wide.png"
OUT_W, OUT_H = 1920, 1080
FPS = 25
# Region Nithya may occupy, in the 1280x720 crop's coordinates (head + hair + torso + hands).
ROI = np.array([[150, 150], [640, 150], [700, 330], [900, 560], [900, 720], [120, 720], [160, 400]], np.int32)


def probe(path: Path) -> tuple[int, int, float]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout.strip().split(",")
    num, den = out[2].split("/")
    return int(out[0]), int(out[1]), float(num) / float(den)


def frames(path: Path, w: int, h: int):
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={FPS}", "-f", "rawvideo",
                          "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    n = w * h * 3
    while True:
        buf = p.stdout.read(n)
        if len(buf) < n:
            break
        yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    p.wait()


def writer(path: Path, w: int, h: int, audio: Path):
    return subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                             "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-i", str(audio),
                             "-vf", "noise=alls=4:allf=t", "-c:v", "libx264", "-crf", "17", "-preset", "slow",
                             "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", str(path)],
                            stdin=subprocess.PIPE)


def match_stats(src: np.ndarray, ref: np.ndarray, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-channel LAB mean/std mapping that makes `src` match `ref` on the background (mask==0)."""
    a = cv2.cvtColor(src, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    b = cv2.cvtColor(ref, cv2.COLOR_BGR2LAB).reshape(-1, 3).astype(np.float32)
    bg = mask.reshape(-1) < 0.05
    sa, sb = a[bg], b[bg]
    scale = sb.std(0) / np.maximum(sa.std(0), 1e-3)
    return scale, sb.mean(0) - sa.mean(0) * scale


def apply_lab(img: np.ndarray, scale: np.ndarray, shift: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32) * scale + shift
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gen", default=str(M / "gpu_out/n01.mp4"))
    args = ap.parse_args()
    gen = Path(args.gen)
    gw, gh, _ = probe(gen)
    box = [int(v) for v in (M / "crop_box.txt").read_text().strip().split(",")]
    plate = cv2.imread(str(PLATE))
    plate_crop_gen = cv2.resize(plate[box[1]:box[3], box[0]:box[2]], (gw, gh), interpolation=cv2.INTER_LANCZOS4)
    roi = np.zeros((720, 1280), np.float32)
    cv2.fillPoly(roi, [ROI], 1.0)
    roi = cv2.GaussianBlur(cv2.resize(roi, (gw, gh)), (0, 0), sigmaX=gw / 60)

    # wide output geometry: plate scaled to 1920x1080, crop box scaled with it
    sx = OUT_W / plate.shape[1]
    bx = [round(box[0] * sx), round(box[1] * sx), round(box[2] * sx), round(box[3] * sx)]
    bw, bh = bx[2] - bx[0], bx[3] - bx[1]
    plate_out = cv2.resize(plate, (OUT_W, OUT_H), interpolation=cv2.INTER_AREA)

    audio = M / "line.mp3"
    close = writer(M / "n01_close_1080p.mp4", 1920, 1080, audio)
    wide = writer(M / "n01_wide_1080p.mp4", OUT_W, OUT_H, audio)
    ema, cm = None, None
    for f in frames(gen, gw, gh):
        diff = cv2.GaussianBlur(np.abs(f.astype(np.int16) - plate_crop_gen.astype(np.int16)).max(2)
                                .astype(np.float32), (0, 0), 3)
        m = np.clip((diff - 10.0) / 14.0, 0, 1)
        m = cv2.dilate(m, np.ones((15, 15), np.uint8))
        m = cv2.GaussianBlur(m, (0, 0), 6) * roi
        ema = m if ema is None else 0.6 * ema + 0.4 * m  # temporal smoothing against edge flicker
        if cm is None:  # colour match once, on the background (stable across the clip)
            cm = match_stats(f, plate_crop_gen, ema)
        fc = apply_lab(f, *cm)
        a = ema[..., None]
        comp = (fc.astype(np.float32) * a + plate_crop_gen.astype(np.float32) * (1 - a)).astype(np.uint8)
        close.stdin.write(cv2.resize(comp, (1920, 1080), interpolation=cv2.INTER_LANCZOS4).tobytes())
        small = cv2.resize(fc, (bw, bh), interpolation=cv2.INTER_AREA).astype(np.float32)
        sa = cv2.resize(ema, (bw, bh))[..., None]
        out = plate_out.copy()
        region = out[bx[1]:bx[3], bx[0]:bx[2]].astype(np.float32)
        out[bx[1]:bx[3], bx[0]:bx[2]] = (small * sa + region * (1 - sa)).astype(np.uint8)
        wide.stdin.write(out.tobytes())
    for w in (close, wide):
        w.stdin.close()
        w.wait()
    print("wrote", M / "n01_close_1080p.mp4", M / "n01_wide_1080p.mp4")


if __name__ == "__main__":
    main()
