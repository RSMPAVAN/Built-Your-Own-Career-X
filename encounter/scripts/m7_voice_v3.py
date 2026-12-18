"""Nithya's voice fixed (owner 2026-12-18: "echo, more USA not Indian").

Measured: the echo (~43 ms) and the accent are in the ElevenLabs takes themselves (c03 raw mp3 has the same
echo as the final), and the only reference we have (assets/locked/voice/nithya_voice_ref_trim.wav) is 2.3 s
with its own room echo, so cloning from it would copy the room. So: a designed voice, Indian accent, dry
close-mic; 3 previews, the system picks the driest one whose pitch is nearest the reference (owner may
overrule). Her lines are re-voiced; Gandhi's converted lines are reused unchanged (no GPU). Output:
data/review/gandhi_conv_v3/{conversation.wav,timings.json,lines/}.

    python scripts/m7_voice_v3.py
"""

from __future__ import annotations

import base64
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import m6b_gandhi_dialogue as v2  # noqa: E402  (SCRIPT, median_f0, ff)
from navura_core.cost_ledger import CostLedger  # noqa: E402
from navura_core.db import connect_shared  # noqa: E402
from navura_core.elevenlabs_client import ElevenLabsClient  # noqa: E402
from navura_core.events import EventLog  # noqa: E402
from navura_core.security import load_env  # noqa: E402
from navura_core.voice.dialogue import Line, assemble_dialogue  # noqa: E402

OUT = ROOT / "data/review/gandhi_conv_v3"
V2 = ROOT / "data/review/gandhi_conv_v2"
REF = ROOT / "assets/locked/voice/nithya_voice_ref_trim.wav"
DESC = ("A warm, confident Indian woman in her early thirties, a professional podcast host from Hyderabad. "
        "She speaks English with a clear, natural Indian accent: soft retroflex t and d, Indian vowel colour, "
        "never American. Medium pitch, friendly and articulate, calm pace. Dry close-mic studio recording, "
        "no reverb, no room echo, no background noise.")
SETTINGS = {"stability": 0.55, "similarity_boost": 0.85, "style": 0.0, "use_speaker_boost": True}


def echo(wav: Path) -> float:
    """Strongest autocorrelation peak at 30-400 ms (0 = dry); the same measure that found the echo."""
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), "-ac", "1", "-ar", "16000",
                                      "-f", "f32le", "-"], capture_output=True, check=True).stdout, np.float32)
    x = x - x.mean()
    n = len(x)
    ac = np.fft.irfft(np.abs(np.fft.rfft(x, 2 * n)) ** 2)[:n]
    ac /= ac[0]
    lag = np.arange(n) / 16000
    return float(ac[(lag > 0.03) & (lag < 0.4)].max())


def voice(cl: ElevenLabsClient) -> dict:
    f = OUT / "nithya_voice.json"
    if f.exists():
        return json.loads(f.read_text())
    text = " ".join(t for _, s, t, _ in v2.SCRIPT if s == "nithya")
    text = (text + " Welcome back to The Encounter, the podcast where history sits across the table.")[:1000]
    # target pitch = the voice the audience already knows (v2 lines, ~230 Hz); the 2.3 s REF gives an
    # octave error (122 Hz) on YIN, so it is not used for pitch
    ref_f0 = float(np.median([v2.median_f0(V2 / "lines" / f"{lid}_nithya.wav")
                              for lid, s_, *_ in v2.SCRIPT if s_ == "nithya"]))
    prev = cl.design_voice(DESC, text, correlation_id="nithya-v3-design")
    rows = []
    for i, p in enumerate(prev, 1):
        mp3, wav = OUT / f"preview{i}.mp3", OUT / f"preview{i}.wav"
        mp3.write_bytes(base64.b64decode(p["audio_base_64"]))
        v2.ff("-i", str(mp3), "-ac", "1", "-ar", "22050", str(wav))
        f0 = v2.median_f0(wav)
        rows.append({"preview": i, "f0_hz": round(f0), "echo": round(echo(wav), 3),
                     "pitch_off": round(abs(np.log2(max(f0, 1) / ref_f0)), 3), "gid": p["generated_voice_id"]})
    ok = [r for r in rows if r["echo"] < 0.06] or rows  # dry takes only (v2 lines measured 0.08-0.24)
    pick = min(ok, key=lambda r: (r["pitch_off"], r["echo"]))  # then the pitch the audience knows
    vid = cl.save_designed_voice("Nithya v3 (Indian accent, dry)", DESC, pick["gid"])
    info = {"voice_id": vid, "picked": pick["preview"], "ref_f0_hz": round(ref_f0), "previews": rows,
            "why": "dry preview closest to her v2 pitch"}
    f.write_text(json.dumps(info, indent=2) + "\n")
    return info


def main() -> None:
    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    cl = ElevenLabsClient.from_env(env, ledger=CostLedger(log))
    (OUT / "lines").mkdir(parents=True, exist_ok=True)
    info = voice(cl)
    print("voice:", {k: info[k] for k in ("voice_id", "picked", "ref_f0_hz")}, info["previews"])
    lines = []
    for lid, spk, text, gap in v2.SCRIPT:
        if spk == "nithya":
            mp3, wav = OUT / "lines" / f"{lid}_nithya.mp3", OUT / "lines" / f"{lid}_nithya.wav"
            if not mp3.exists():
                cl.tts(info["voice_id"], text, mp3, voice_settings=SETTINGS, correlation_id=f"nithya-v3-{lid}")
            if not wav.exists():
                v2.ff("-i", str(mp3), "-ac", "1", "-ar", "44100", str(wav))
            src = wav
        else:
            src = OUT / "lines" / f"{lid}_paced.wav"
            if not src.exists():
                shutil.copy(V2 / "gpu_out" / f"{lid}_paced.wav", src)  # Gandhi unchanged: converted in v2
        lines.append(Line(id=lid, speaker=spk, wav=src, gap_before=gap))
    cl.close()
    path, tims = assemble_dialogue(lines, OUT)
    final = OUT / "conversation.wav"
    path.replace(final)
    for lid, spk, *_ in v2.SCRIPT:
        if spk == "nithya":
            print(lid, "echo", round(echo(OUT / "lines" / f"{lid}_nithya.wav"), 3),
                  "(v2:", round(echo(V2 / "lines" / f"{lid}_nithya.wav"), 3), ")")
    print("wrote", final, f"{tims[-1].end:.1f} s")


if __name__ == "__main__":
    main()
