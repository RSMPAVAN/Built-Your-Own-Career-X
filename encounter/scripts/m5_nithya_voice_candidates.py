"""M5 / G5: make Nithya voice candidates with ElevenLabs Voice Design (spec §7, M5).

Two sets, same description and preview text:
  d = description only (eleven_multilingual_ttv_v2), the spec's v1 method
  r = description + her 2.3 s clip as a style reference (eleven_ttv_v3, prompt_strength 0.5);
      still a designed voice, not a clone
Writes data/review/voice_m5/<set><n>.mp3 + candidates.json. Every call logs cost.voice.

Run: python scripts/m5_nithya_voice_candidates.py [--sets d,r]
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path

from navura_core.cost_ledger import CostLedger
from navura_core.db import connect_shared
from navura_core.elevenlabs_client import ElevenLabsClient
from navura_core.events import EventLog
from navura_core.security import load_env

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "assets/locked/voice/nithya_voice_ref_trim.wav"
OUT = ROOT / "data/review/voice_m5"

# Round 1 (2026-12-13) was rejected by the owner at G5: "childish and faster".
# Round 2: mature, slow, warm, polished English.
DESCRIPTION = (
    "A mature, elegant female podcast host in her early thirties with a calm, low-medium voice. She "
    "speaks slowly and deliberately, with relaxed pauses between phrases. Warm, rich and soothing tone, "
    "never girlish or bubbly. Polished, articulate English with a soft, refined Indian accent and clear "
    "diction. Close-mic studio recording, no background noise."
)
TEXT = (
    "Hello... and welcome to The Encounter. I'm Nithya. Every episode, one remarkable person sits "
    "across from me, in this studio. And we talk, the way old friends do. Honest questions. Real "
    "stories. And a few surprises, along the way. So... let's begin."
)
SETS = {
    "d": {"model_id": "eleven_multilingual_ttv_v2", "options": {}},
    "r": {"model_id": "eleven_ttv_v3", "options": {"prompt_strength": 0.75}},
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sets", default="d,r")
    ap.add_argument("--round", default="round2", help="subfolder of data/review/voice_m5")
    args = ap.parse_args()
    env = load_env()
    log = EventLog(connect_shared(ROOT / "data/encounter.db"))
    client = ElevenLabsClient.from_env(env, ledger=CostLedger(log, cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3))))
    out = OUT / args.round
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "candidates.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {
        "description": DESCRIPTION, "text": TEXT, "candidates": []}
    for key in args.sets.split(","):
        cfg = SETS[key]
        opts = dict(cfg["options"])
        if key == "r":
            opts["reference_audio_base64"] = base64.b64encode(REF.read_bytes()).decode()
        previews = client.design_voice(DESCRIPTION, TEXT, model_id=cfg["model_id"], options=opts,
                                       correlation_id=f"m5-g5-{key}")
        manifest["candidates"] = [c for c in manifest["candidates"] if c["set"] != key]
        for i, p in enumerate(previews, 1):
            name = f"{key}{i}.mp3"
            (out / name).write_bytes(base64.b64decode(p["audio_base_64"]))
            manifest["candidates"].append({"set": key, "file": name, "model_id": cfg["model_id"],
                                           "generated_voice_id": p["generated_voice_id"],
                                           "duration_secs": p.get("duration_secs")})
            print(key, name, p.get("duration_secs"))
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
    print("credits left:", client.credits_left())
    client.close()


if __name__ == "__main__":
    main()
