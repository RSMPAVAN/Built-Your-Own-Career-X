"""Living-actor style test (owner, 2026-12-15): ~60 s Nithya + a FICTIONAL Telugu film star.

Arjun Varma and his film "Kondapalli" are invented. His voice is designed from a written description
(ElevenLabs Voice Design); it is not cloned from, or modelled on, any real person. Tests the modern
actor register: natural pace, contractions, light Telugu-English flavour, warmth and humour.

Out: data/review/fictional_actor/{guest_preview*.mp3, guest.json, lines/, conversation.wav, timings.json}
Run: python scripts/m7_fictional_actor_dialogue.py
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

from navura_core.cost_ledger import CostLedger
from navura_core.db import connect_shared
from navura_core.elevenlabs_client import ElevenLabsClient
from navura_core.events import EventLog
from navura_core.security import load_env
from navura_core.voice.dialogue import Line, assemble_dialogue
from navura_core.voice.speech_profile import measure_wpm, spoken_words

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/review/fictional_actor"
NITHYA = "KI38n00DL4kJiNTYx0dh"  # CONSTRAINTS.md, locked at G5

GUEST_DESC = (
    "A Telugu man in his late forties, a film actor. Deep, calm and warm voice with a relaxed, confident "
    "pace and a quiet smile in it. Natural Indian English with a light Hyderabad Telugu accent. "
    "Conversational, never theatrical. Close-mic studio recording, no background noise."
)
GUEST_PREVIEW = (
    "Honestly, I didn't plan to be an actor. I wanted to be a cricketer. But my father said, first finish "
    "your degree, then we'll see. And by the time I finished, cinema had already found me. So, here we are."
)
GUEST_SPEED = 0.85  # relaxed modern speaker (0.95 gave 196-206 wpm on short lines)

SCRIPT = [  # (id, speaker, text, gap_before override or None)
    ("l01", "nithya", "Arjun, Kondapalli is about a family of toy carvers. Why this story, and why now?", None),
    ("l02", "guest", "See, I grew up near that village. Every summer, we'd go and watch them carve. "
                     "Soft wood, bright colours... and so much patience. I always felt nobody had told their story properly.", None),
    ("l03", "nithya", "So it's personal.", -0.12),
    ("l04", "guest", "Very personal. Actually, I still have one small elephant they gave me. It's sitting on my desk right now.", None),
    ("l05", "nithya", "Did you learn to carve for the role?", None),
    ("l06", "guest", "I tried! For three months. The old man who taught me, he laughed at my first elephant. "
                     "He said, this looks like a buffalo with problems.", None),
    ("l07", "nithya", "A buffalo with problems!", -0.1),
    ("l08", "guest", "Yes, yes... <break time=\"0.4s\" /> But by the end, he let me keep one. <break time=\"0.3s\" /> That was a bigger award for me than any box office.", None),
    ("l09", "nithya", "What do you hope people take home from the film?", None),
    ("l10", "guest", "Just... slow down a little. Those families spend a week on one toy. "
                     "We spend one second scrolling past it. If the film makes you hold one toy in your hand, that's enough.", None),
    ("l11", "nithya", "That's a beautiful thought to end on. Thank you, Arjun.", None),
    ("l12", "guest", "Thank you, Nithya. Lovely talking to you.", None),
]


def main() -> None:
    env = load_env()
    cl = ElevenLabsClient.from_env(env, ledger=CostLedger(EventLog(connect_shared(ROOT / "data/encounter.db")),
                                                         cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3))))
    lines_dir = OUT / "lines"
    lines_dir.mkdir(parents=True, exist_ok=True)

    guest_file = OUT / "guest.json"
    if guest_file.exists():
        guest = json.loads(guest_file.read_text())
    else:
        prev = cl.design_voice(GUEST_DESC, GUEST_PREVIEW, correlation_id="fictional-actor-guest")
        for i, p in enumerate(prev, 1):
            (OUT / f"guest_preview{i}.mp3").write_bytes(base64.b64decode(p["audio_base_64"]))
        vid = cl.save_designed_voice("Encounter test guest (fictional actor Arjun Varma)", GUEST_DESC,
                                     prev[0]["generated_voice_id"])
        guest = {"voice_id": vid, "description": GUEST_DESC, "preview": "guest_preview1.mp3",
                 "fictional": True, "speed": GUEST_SPEED}
        guest_file.write_text(json.dumps(guest, indent=2) + "\n")

    voices = {"nithya": NITHYA, "guest": guest["voice_id"]}
    lines = []
    for lid, spk, text, gap in SCRIPT:
        mp3 = lines_dir / f"{lid}_{spk}.mp3"
        if not mp3.exists():
            vs = {"speed": GUEST_SPEED} if spk == "guest" else None
            cl.tts(voices[spk], text, mp3, voice_settings=vs, correlation_id=f"fictional-actor-{lid}")
        if spk == "guest":
            print(lid, round(measure_wpm(mp3, spoken_words(text))), "wpm")
        lines.append(Line(id=lid, speaker=spk, wav=mp3, gap_before=gap))
    result = assemble_dialogue(lines, OUT)
    (OUT / "dialogue.wav").rename(OUT / "conversation.wav") if (OUT / "dialogue.wav").exists() else None
    print(result)
    cl.close()


if __name__ == "__main__":
    main()
