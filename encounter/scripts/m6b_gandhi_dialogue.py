"""Owner test (2026-12-13): one finished ~60 s conversation, Nithya + Gandhi (archive guest).

Spec §8 stage 8: a guest with real archive recordings is never cloned on ElevenLabs. Each of his
lines is spoken first by a clean designed voice of matching age, accent and pace, then
converted to his timbre with Seed-VC (RunPod) against the restored 1931 public-domain reference
(M5). Both voices then share one mic chain, natural gaps, overlaps and a room-tone bed.
§21.3: he speaks from his own lifetime; modern facts come from Nithya; no invented "famous quotes".

Facts used: 1931 London visit for the Second Round Table Conference; he stayed at Kingsley Hall
in Bow, East London; the RBI "Mahatma Gandhi series" banknotes since 1996.

v2 (2026-12-14, listener feedback "too professional for his natural tone"): his lines rewritten to
his measured register (navura_core/voice/speech_profile.py on the 1931 transcript) and voiced at his
pace: ElevenLabs speed + break tags from the profile, then fit_pace() toward his words per minute.
Extra fact: he carried his spinning wheel and spun on the voyage (Commons photo, 1931).

Out: data/review/gandhi_conv_v2/{lines/, gpu_out/, conversation.wav, timings.json} (v1 kept in gandhi_conv/)
Run: python scripts/m6b_gandhi_dialogue.py
"""
from __future__ import annotations

import base64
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
from navura_core.voice.dialogue import Line, assemble_dialogue
from navura_core.voice.speech_profile import (add_breaks, delivery, fit_pace, lint_line, load_profile,
                                              measure_wpm, spoken_words)
from verticals.encounter.stages.gpu import Item, build_job, estimate_usd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/review/gandhi_conv_v2"
V1 = ROOT / "data/review/gandhi_conv"           # clean voice designed in v1 is reused
PROFILE = V1 / "speech_profile.json"            # built from the 1931 transcript
REF = ROOT / "data/review/voice_m5/archive/timbre_ref.wav"
REF_F0 = 134.0  # median voiced pitch of REF (YIN, 2026-12-13)
JOB_ID = "gandhi-conv-voice-v2"
VOICE_GPUS = ["NVIDIA GeForce RTX 4090", "NVIDIA L4", "NVIDIA RTX A5000", "NVIDIA GeForce RTX 3090",
              "NVIDIA RTX A4500", "NVIDIA RTX 4000 Ada Generation", "NVIDIA A40", "NVIDIA L40S",
              "NVIDIA RTX A6000"]

CLEAN_DESC = (
    "A gentle, soft-spoken Indian man in his early sixties. Thin, light, slightly high voice, very calm "
    "and unhurried, speaking English with a Gujarati Indian accent from the 1930s. Warm, humble, a quiet "
    "smile in the voice, careful pauses. Close-mic studio recording, no background noise."
)

SCRIPT = [  # (id, speaker, text, gap_before)
    ("c01", "nithya", "Gandhiji, thank you for sitting with me. In 1931 you sailed to London for the Round Table Conference. What did you hope to bring back?", None),
    ("c02", "guest", "I carried very little with me. A few clothes... my spinning wheel... and much hope. I went to tell England, in all humility, that India seeks nothing that is not already her own.", None),
    ("c03", "nithya", "And yet you didn't stay in a hotel. You stayed in the East End, at Kingsley Hall.", None),
    ("c04", "guest", "The poor of London are my people also. So I lived amongst them. Every morning I walked in those streets, and the children walked with me. I confess, I learnt more from them than from the conference.", None),
    ("c05", "nithya", "Today, almost a hundred years later, your face is on every Indian banknote.", None),
    ("c06", "guest", "On money? Hmm... Then I do hope people will also remember that I kept very little of it.", -0.1),
    ("c07", "nithya", "What would you say to a young person listening tonight?", None),
    ("c08", "guest", "Begin with yourself. Be truthful in small things, in your daily affairs. The larger things will follow. I have no other method. I have only tried it in my own life... and I have often failed.", None),
    ("c09", "nithya", "Thank you, Gandhiji.", None),
]


def ff(*a: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)


def median_f0(path: Path) -> float:
    """YIN median pitch of voiced frames (Hz)."""
    with wave.open(str(path)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    win, hop, tmin, tmax, out = int(.03 * sr), int(.01 * sr), int(sr / 400), int(sr / 70), []
    for i in range(0, len(x) - win - tmax, hop):
        fr = x[i:i + win + tmax]
        if np.sqrt(np.mean(fr[:win] ** 2)) < 0.02:
            continue
        d = np.array([np.sum((fr[:win] - fr[t:t + win]) ** 2) for t in range(tmax)])
        cm = d.copy()
        cm[1:] = d[1:] * np.arange(1, tmax) / np.maximum(np.cumsum(d[1:]), 1e-12)
        c = np.where(cm[tmin:] < 0.3)[0]
        if len(c):
            out.append(sr / (tmin + c[0]))
    return float(np.median(out)) if out else 0.0


def clean_voice(cl: ElevenLabsClient) -> dict:
    f = V1 / "clean_voice.json"
    if f.exists():
        return json.loads(f.read_text())
    text = " ".join(t for _, s, t, _ in SCRIPT if s == "guest")[:1000]
    prev = cl.design_voice(CLEAN_DESC, text, correlation_id="gandhi-clean-design")
    scores = []
    for i, p in enumerate(prev, 1):
        mp3, wav = OUT / f"clean_preview{i}.mp3", OUT / f"clean_preview{i}.wav"
        mp3.write_bytes(base64.b64decode(p["audio_base_64"]))
        ff("-i", str(mp3), "-ac", "1", "-ar", "22050", str(wav))
        f0 = median_f0(wav)
        scores.append((abs(np.log2(max(f0, 1) / REF_F0)), i, f0, p["generated_voice_id"]))
    scores.sort()
    _, i, f0, gid = scores[0]
    vid = cl.save_designed_voice("Encounter clean take (Gandhi, archive chain)", CLEAN_DESC, gid)
    info = {"voice_id": vid, "preview": i, "f0_hz": round(f0), "ref_f0_hz": REF_F0,
            "all": [{"preview": j, "f0_hz": round(g)} for _, j, g, _ in scores]}
    f.write_text(json.dumps(info, indent=2) + "\n")
    return info


def main() -> None:
    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    ledger = CostLedger(log, cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3)))
    cl = ElevenLabsClient.from_env(env, ledger=ledger)
    lines_dir = OUT / "lines"
    lines_dir.mkdir(parents=True, exist_ok=True)
    clean = clean_voice(cl)
    print("clean voice:", clean)

    voices = {"nithya": env["NITHYA_VOICE_ID"], "guest": clean["voice_id"]}
    prof = load_profile(PROFILE)
    clean_wpm = clean.get("wpm_at_1x", 165.0)  # v1 clean takes measured 151-218 wpm (median ~165)
    deliv = delivery(prof, clean_wpm)
    print("delivery:", deliv)
    for lid, spk, text, _ in SCRIPT:
        if spk == "guest":
            issues = lint_line(text, prof)
            if issues:
                raise SystemExit(f"{lid} does not match his speech profile: {issues}")
    wavs: dict[str, Path] = {}
    for lid, spk, text, _ in SCRIPT:
        mp3, wav = lines_dir / f"{lid}_{spk}.mp3", lines_dir / f"{lid}_{spk}.wav"
        v1_mp3 = V1 / "lines" / f"{lid}_{spk}.mp3"
        if spk == "nithya" and not mp3.exists() and v1_mp3.exists():
            mp3.write_bytes(v1_mp3.read_bytes())  # Nithya's lines are unchanged: no new charge
        if not mp3.exists():
            if spk == "guest":
                cl.tts(voices[spk], add_breaks(text, deliv), mp3, correlation_id=f"gandhi2-{lid}",
                       voice_settings={"speed": deliv["speed"]})
            else:
                cl.tts(voices[spk], text, mp3, correlation_id=f"gandhi2-{lid}")
        if not wav.exists():
            ff("-i", str(mp3), "-ac", "1", "-ar", "44100", str(wav))
        wavs[lid] = wav
    cl.close()

    conv_dir = OUT / "gpu_out"
    guest_ids = [lid for lid, spk, _, _ in SCRIPT if spk == "guest"]
    if not all((conv_dir / f"{lid}.wav").exists() for lid in guest_ids):
        items = [Item(lid, "voice_convert", [wavs[lid], REF], f"{lid}.wav", resolution="audio", seed=42,
                      params={"super_resolve_reference": True, "diffusion_steps": 50,
                              "inference_cfg_rate": 0.7, "f0_condition": False}) for lid in guest_ids]
        rel = build_job(ROOT, "gandhi-conv", JOB_ID, items)
        job = load_job(ROOT / rel, estimate_usd=estimate_usd(items))
        # its own pod, so stopping it never touches the M6 talking-shot pod
        prov = RunPodProvider.from_env(env, pod_name="encounter-gpu-voice")
        prov.gpu_types = VOICE_GPUS
        res = GpuBridge(log, [prov], ledger, timeout_s=3600, poll_s=15).run_job(job, conv_dir,
                                                                                 correlation_id="gandhi-gpu")
        print("gpu:", res.gpu_seconds, "s", res.usd, "$")

    lines = []
    for lid, spk, text, gap in SCRIPT:
        src = wavs[lid]
        if spk == "guest":
            src = conv_dir / f"{lid}_paced.wav"
            f = fit_pace(conv_dir / f"{lid}.wav", src, words=spoken_words(text), target_wpm=prof.wpm)
            print(lid, "tempo", f, "->", round(measure_wpm(src, spoken_words(text))), "wpm (target", prof.wpm, ")")
        lines.append(Line(id=lid, speaker=spk, wav=src, gap_before=gap))
    path, tims = assemble_dialogue(lines, OUT)
    final = OUT / "conversation.wav"
    path.replace(final)
    print("wrote", final, f"{tims[-1].end + 0.8:.1f} s")


if __name__ == "__main__":
    main()
