"""Telugu version of the fictional-actor test (owner, 2026-12-15).

Same invented guest (Arjun Varma, film "Kondapalli") and his designed voice from
data/review/fictional_actor/guest.json; Nithya's locked voice. eleven_multilingual_v2 has no Telugu,
so this uses eleven_v4 (Telugu supported; checked on /v1/models 2026-12-15). v4 ignores
voice_settings.speed and SSML breaks: pacing comes from punctuation, "..." and audio tags.

Out: data/review/fictional_actor_te/{lines/, conversation.wav, timings.json}
Run: python scripts/m7_fictional_actor_telugu.py
"""
from __future__ import annotations

import json
from pathlib import Path

from navura_core.cost_ledger import CostLedger
from navura_core.db import connect_shared
from navura_core.elevenlabs_client import ElevenLabsClient
from navura_core.events import EventLog
from navura_core.media import ff
from navura_core.security import load_env
from navura_core.voice.dialogue import Line, assemble_dialogue

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data/review/fictional_actor_te"
GUEST = ROOT / "data/review/fictional_actor/guest.json"
NITHYA = "KI38n00DL4kJiNTYx0dh"  # CONSTRAINTS.md, locked at G5
MODEL = "eleven_v4"

SCRIPT = [  # (id, speaker, text, gap_before override or None)
    ("l01", "nithya", "అర్జున్ గారు, కొండపల్లి... బొమ్మలు చెక్కే ఒక కుటుంబం కథ. ఈ కథనే ఎందుకు ఎంచుకున్నారు?", None),
    ("l02", "guest", "చూడండి... నేను ఆ ఊరి దగ్గరే పెరిగాను. ప్రతి summer అక్కడికి వెళ్ళి, వాళ్ళు బొమ్మలు చెక్కుతుంటే "
                     "అలా చూస్తూ కూర్చునేవాడిని. మెత్తటి చెక్క, రంగులు... ఇంకా, ఎంతో ఓపిక. "
                     "వాళ్ళ కథ ఎవరూ సరిగ్గా చెప్పలేదని, నాకు ఎప్పుడూ అనిపించేది.", None),
    ("l03", "nithya", "అంటే... ఇది మీకు చాలా personal కథ.", -0.12),
    ("l04", "guest", "చాలా personal. నిజానికి, వాళ్ళు నాకు ఇచ్చిన ఒక చిన్న ఏనుగు బొమ్మ... ఇప్పటికీ నా table మీదే ఉంది.", None),
    ("l05", "nithya", "ఈ పాత్ర కోసం మీరు చెక్కడం నేర్చుకున్నారా?", None),
    ("l06", "guest", "[laughs] Try చేశానండీ! మూడు నెలలు. నాకు నేర్పించిన పెద్దాయన, నా మొదటి ఏనుగుని చూసి నవ్వేశారు. "
                     "'ఇది ఏనుగు కాదు బాబూ... ఏదో కష్టాల్లో ఉన్న గేదెలా ఉంది' అన్నారు.", None),
    ("l07", "nithya", "[laughs] కష్టాల్లో ఉన్న గేదె!", -0.1),
    ("l08", "guest", "అవునండీ, అవును... కానీ చివరికి, నేను చెక్కిన ఒక బొమ్మని నన్నే ఉంచుకోమన్నారు. "
                     "ఏ box office కన్నా... అదే నాకు పెద్ద award.", None),
    ("l09", "nithya", "ఈ సినిమా చూశాక, ప్రేక్షకులు ఏం తీసుకెళ్ళాలని మీ ఆశ?", None),
    ("l10", "guest", "కొంచెం... నెమ్మదించండి, అంతే. ఆ కుటుంబాలు ఒక్క బొమ్మ కోసం వారం రోజులు కష్టపడతారు. "
                     "మనం ఒక్క second లో scroll చేసి వెళ్ళిపోతాం. ఈ సినిమా చూశాక, ఒక్క బొమ్మని చేతిలోకి తీసుకుని "
                     "చూస్తే... అది చాలు.", None),
    ("l11", "nithya", "ఎంత అందమైన మాట. Thank you, అర్జున్ గారు.", None),
    ("l12", "guest", "Thank you, నిత్య గారు. మీతో మాట్లాడటం చాలా బాగుంది.", None),
]


def main() -> None:
    env = load_env()
    cl = ElevenLabsClient.from_env(env, ledger=CostLedger(EventLog(connect_shared(ROOT / "data/encounter.db")),
                                                         cap_usd=float(env.get("SPEND_CAP_USD_PER_DAY", 3))))
    lines_dir = OUT / "lines"
    lines_dir.mkdir(parents=True, exist_ok=True)
    voices = {"nithya": NITHYA, "guest": json.loads(GUEST.read_text())["voice_id"]}
    lines = []
    for lid, spk, text, gap in SCRIPT:
        mp3 = lines_dir / f"{lid}_{spk}.mp3"
        if not mp3.exists():
            cl.tts(voices[spk], text, mp3, model_id=MODEL, correlation_id=f"fictional-actor-te-{lid}")
        sec = ff.info(mp3).duration
        print(lid, spk, f"{sec:.1f}s", f"{len(text) / sec:.1f} chars/s")
        lines.append(Line(id=lid, speaker=spk, wav=mp3, gap_before=gap))
    wav, timings = assemble_dialogue(lines, OUT)
    wav.rename(OUT / "conversation.wav")
    print("end", timings[-1].end)
    cl.close()


if __name__ == "__main__":
    main()
