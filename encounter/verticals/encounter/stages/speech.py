"""Guest speech profile for archive guests (owner request 2026-12-14): how the real guest spoke,
measured from their restored recording(s) in `guest/voice/archive/`, used three times:

  script     -> the writer gets `style_card()` (register, sentence length, no contractions, ...)
  script_qa  -> every guest line is checked with `lint_line()`; findings go back to the writer
  voices     -> clean takes use the profile's ElevenLabs speed + break tags; after Seed-VC each
                line is paced toward the guest's measured words per minute (`fit_pace`)

Files: guest/voice/archive_transcript.json (faster-whisper, word timings) and
guest/voice/speech_profile.json. Both are cached; delete them to re-measure.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from navura_core.voice.speech_profile import SpeechProfile, build_profile, load_profile
from verticals.encounter.stages.common import AUDIO_EXT

PROFILE = "guest/voice/speech_profile.json"
TRANSCRIPT = "guest/voice/archive_transcript.json"


def archive_files(ep_dir: Path) -> list[Path]:
    d = ep_dir / "guest" / "voice" / "archive"
    return sorted(p for p in d.glob("*") if p.suffix.lower() in AUDIO_EXT) if d.is_dir() else []


def ensure_speech_profile(ep_dir: Path, guest_name: str = "guest", *,
                          transcribe: Callable[..., object] | None = None) -> SpeechProfile | None:
    """The cached profile, or measure it from the first archive recording; None without archive audio."""
    prof = ep_dir / PROFILE
    if prof.exists():
        return load_profile(prof)
    files = archive_files(ep_dir)
    if not files:
        return None
    tr_path = ep_dir / TRANSCRIPT
    if not tr_path.exists():
        if transcribe is None:
            from navura_core.voice.archive import transcribe  # noqa: PLC0415 - heavy import only when needed
        transcribe(files[0], out_json=tr_path)
    transcript = json.loads(tr_path.read_text())
    p = build_profile(transcript, name=guest_name, source=files[0].name)
    p.save(prof)
    return p
