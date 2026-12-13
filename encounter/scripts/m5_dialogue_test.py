"""M5: 60 s two-speaker English dialogue test (spec M5, §8 stage 8 step 5).

Nithya (locked voice) + a fictional test guest designed with Voice Design (no real person).
Each line -> ElevenLabs TTS (cost.voice logged) -> navura_core.voice.dialogue.assemble_dialogue.
Out: data/review/voice_m5/dialogue/{lines/*.mp3, dialogue.wav, timings.json, guest.json}

Run: python scripts/m5_dialogue_test.py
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

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/review/voice_m5/dialogue"
NITHYA = "KI38n00DL4kJiNTYx0dh"  # CONSTRAINTS.md, locked at G5

GUEST_DESC = (
    "A kind, gravelly Indian man in his late sixties, a retired railway station master from Kerala. "
    "Slow, warm storyteller's voice with a gentle chuckle, Indian English accent, clear diction. "
    "Close-mic studio recording, no background noise."
)
GUEST_PREVIEW = (
    "Forty one years I worked at that station. Every morning at five, the first train came, and I was "
    "there on the platform, with my flag and my whistle. People think trains are about machines. No. "
    "They are about people waiting for people."
)

SCRIPT = [  # (id, speaker, text, gap_before override or None)
    ("l01", "nithya", "You worked at the same station for forty-one years. What kept you there?", None),
    ("l02", "guest", "The people, madam. The same faces, every morning. You start to know their whole lives.", None),
    ("l03", "nithya", "Their whole lives?", -0.15),
    ("l04", "guest", "Yes! A boy who took the five-ten train to college... ten years later, he came back with his own son, to show him the station.", None),
    ("l05", "nithya", "That must have meant a lot to you.", None),
    ("l06", "guest", "It did. He said, uncle, you were the first person I saw every day. I didn't know what to say. I just blew my whistle.", None),
    ("l07", "nithya", "That's lovely. And the day you retired... what was that like?", None),
    ("l08", "guest", "Quiet. Very quiet. I came home at nine, and I did not know what to do with my hands.", None),
    ("l09", "nithya", "So what did you do?", None),
    ("l10", "guest", "For a month, I still went back every morning, to sit on the bench. Then the new station master said, sir, please... go home.", None),
    ("l11", "nithya", "He sent you home!", -0.1),
    ("l12", "guest", "He was right. Now I make my tea at five, and listen for the first train from my window.", None),
    ("l13", "nithya", "Forty-one years... and you still hear it.", None),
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
        prev = cl.design_voice(GUEST_DESC, GUEST_PREVIEW, correlation_id="m5-dialogue-guest")
        for i, p in enumerate(prev, 1):
            (OUT / f"guest_preview{i}.mp3").write_bytes(base64.b64decode(p["audio_base_64"]))
        # Test guest only (not a locked asset): keep the first preview.
        vid = cl.save_designed_voice("Encounter test guest (station master)", GUEST_DESC,
                                     prev[0]["generated_voice_id"])
        guest = {"voice_id": vid, "description": GUEST_DESC, "preview": "guest_preview1.mp3"}
        guest_file.write_text(json.dumps(guest, indent=2) + "\n")

    voices = {"nithya": NITHYA, "guest": guest["voice_id"]}
    lines = []
    for lid, spk, text, gap in SCRIPT:
        mp3 = lines_dir / f"{lid}_{spk}.mp3"
        if not mp3.exists():
            cl.tts(voices[spk], text, mp3, correlation_id=f"m5-dialogue-{lid}")
        lines.append(Line(id=lid, speaker=spk, wav=mp3, gap_before=gap))
    result = assemble_dialogue(lines, OUT)
    print(result)
    cl.close()


if __name__ == "__main__":
    main()
