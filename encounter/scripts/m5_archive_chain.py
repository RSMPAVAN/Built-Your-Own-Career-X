"""M5: archive-guest voice chain end to end on one public-domain recording (spec §8 stage 8).

Source: "Gandhi - His Spiritual Message to the World, 17 October 1931" (Wikimedia Commons,
public domain, from archive.org). Test only: never cloned on ElevenLabs (§8).

  Mac:    fetch -> Demucs vocals -> DeepFilterNet -> VoiceFixer -> pick a 20-60 s timbre reference
          -> clean take (ElevenLabs, the fictional test-guest voice) of a line from this speech
  RunPod: AudioSR (reference to 48 kHz) -> Seed-VC (clean take -> his timbre); the pod always stops
Every step is cached in data/review/voice_m5/archive/; costs log as cost.voice / cost.gpu.

Run: python scripts/m5_archive_chain.py [--phase mac|gpu|all]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import wave
from pathlib import Path

import numpy as np

from navura_core.cost_ledger import CostLedger
from navura_core.db import connect_shared
from navura_core.elevenlabs_client import ElevenLabsClient
from navura_core.events import EventLog
from navura_core.gpu_bridge import GpuBridge, load_job
from navura_core.gpu_bridge.runpod_provider import RunPodProvider
from navura_core.security import load_env
from navura_core.voice import archive, restore

ROOT = Path(__file__).resolve().parents[1]
A = ROOT / "data/review/voice_m5/archive"
URL = ("https://upload.wikimedia.org/wikipedia/commons/9/97/"
       "Gandhi_-_His_Spiritual_Message_to_the_World%2C_17_October_1931.mp3")
CLEAN_LINE = ("There is an indefinable, mysterious power that pervades everything. "
              "I feel it, though I do not see it.")  # his words, from this same speech
REF_SECONDS = 30.0
JOB_ID = "m5-archive-voice-convert"
VOICE_GPUS = ["NVIDIA RTX A5000", "NVIDIA GeForce RTX 3090", "NVIDIA A40", "NVIDIA RTX 4000 Ada Generation",
              "NVIDIA RTX A4500", "NVIDIA L4", "NVIDIA RTX 2000 Ada Generation"]


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def _read_mono(p: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(p)) as w:
        sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
        x = np.frombuffer(w.readframes(n), dtype={2: np.int16, 4: np.int32}[sw]).astype(np.float32)
    x = x.reshape(-1, ch).mean(axis=1) / (2 ** (8 * sw - 1))
    return x, sr


def pick_reference(src: Path, dst: Path, seconds: float = REF_SECONDS) -> dict:
    """Drop long pauses, then take the `seconds` window with the steadiest speech level
    (lowest spread of 50 ms RMS in dB among voiced frames, most voiced frames)."""
    tight = dst.with_name("restored_tight.wav")
    ff("-i", str(src), "-af", "silenceremove=stop_periods=-1:stop_duration=0.6:stop_threshold=-40dB",
       "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(tight))
    x, sr = _read_mono(tight)
    hop = int(0.05 * sr)
    rms = np.array([np.sqrt(np.mean(x[i:i + hop] ** 2)) + 1e-9 for i in range(0, len(x) - hop, hop)])
    db = 20 * np.log10(rms)
    win, best = int(seconds / 0.05), None
    for s in range(0, max(1, len(db) - win), 20):  # 1 s steps
        seg = db[s:s + win]
        voiced = seg[seg > -40]
        if len(voiced) < 0.6 * win:
            continue
        score = np.std(voiced) - 10 * (len(voiced) / win)
        if best is None or score < best[0]:
            best = (score, s)
    start = (best[1] if best else 0) * 0.05
    ff("-ss", f"{start:.2f}", "-t", f"{seconds:.2f}", "-i", str(tight), "-c:a", "pcm_s16le", str(dst))
    return {"start_s_in_tight": round(start, 2), "seconds": seconds}


def mac_phase(env: dict, ledger: CostLedger) -> dict:
    A.mkdir(parents=True, exist_ok=True)
    meta = {"source_url": URL, "license": "Public domain (Wikimedia Commons)"}
    raw = A / "gandhi_1931_raw.mp3"
    if not raw.exists():
        subprocess.run(["curl", "-sSL", "-A", "encounter-build/1.0", "-o", str(raw), URL], check=True)
    src = A / "source.wav"
    if not src.exists():
        ff("-i", str(raw), "-ac", "1", "-ar", "44100", str(src))
    vocals = A / "demucs/htdemucs/source/vocals.wav"
    if not vocals.exists():
        archive.separate_vocals(src, A / "demucs")
    den = A / "denoised.wav"
    if not den.exists():
        restore.denoise(vocals, den)
    res = A / "restored.wav"
    if not res.exists():
        restore.restore(den, res, mode=0)
    ref = A / "timbre_ref.wav"
    if not ref.exists():
        meta["reference"] = pick_reference(res, ref)
    clean = A / "clean_take.mp3"
    if not clean.exists():
        guest = json.loads((ROOT / "data/review/voice_m5/dialogue/guest.json").read_text())
        cl = ElevenLabsClient.from_env(env, ledger=ledger)
        cl.tts(guest["voice_id"], CLEAN_LINE, clean, correlation_id="m5-archive-clean")
        cl.close()
    clean_wav = A / "clean_take.wav"
    if not clean_wav.exists():
        ff("-i", str(clean), "-ac", "1", "-ar", "44100", str(clean_wav))
    meta.update({"clean_line": CLEAN_LINE, "files": ["source.wav", "demucs/htdemucs/source/vocals.wav",
                 "denoised.wav", "restored.wav", "timbre_ref.wav", "clean_take.wav"]})
    (A / "chain.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def gpu_phase(env: dict, log: EventLog, ledger: CostLedger) -> Path:
    from verticals.encounter.stages.gpu import Item, build_job, estimate_usd

    items = [Item("a01", "voice_convert", [A / "clean_take.wav", A / "timbre_ref.wav"], "a01.wav",
                  resolution="audio", params={"super_resolve_reference": True, "diffusion_steps": 30,
                                              "inference_cfg_rate": 0.7, "f0_condition": False})]
    rel = build_job(ROOT, "m5-archive-test", JOB_ID, items)
    job = load_job(ROOT / rel, estimate_usd=estimate_usd(items))
    prov = RunPodProvider.from_env(env)
    # Voice jobs fit in ~16 GB: after the default list, take any of these (volume in EU-RO-1).
    prov.gpu_types = prov.gpu_types + [g for g in VOICE_GPUS if g not in prov.gpu_types]
    bridge = GpuBridge(log, [prov], ledger, timeout_s=3600)
    dest = A / "gpu_out"
    res = bridge.run_job(job, dest, correlation_id="m5-archive-gpu")
    print("gpu result:", res)
    return dest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="all", choices=["mac", "gpu", "all"])
    args = ap.parse_args()
    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    ledger = CostLedger(log, cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3)))
    if args.phase in ("mac", "all"):
        print(json.dumps(mac_phase(env, ledger), indent=2))
    if args.phase in ("gpu", "all"):
        print(gpu_phase(env, log, ledger))


if __name__ == "__main__":
    main()
