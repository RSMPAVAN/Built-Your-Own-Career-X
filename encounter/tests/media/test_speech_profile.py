"""Guest speech profile (owner request 2026-12-14): words + delivery measured from the archive."""
from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from navura_core.voice import speech_profile as sp


def _transcript(text: str, wps: float = 2.0, pause_every: int = 8, pause_s: float = 0.6) -> dict:
    words, t = [], 0.0
    for i, w in enumerate(text.split()):
        words.append({"start": t, "end": t + 0.8 / wps, "word": w})
        t += 1.0 / wps + (pause_s if (i + 1) % pause_every == 0 else 0.0)
    return {"language": "en", "duration": t, "segments": [{"start": 0, "end": t, "text": text, "words": words}]}


FORMAL = ("I do feel that there is a power. Whilst everything changes, the law persists. Hence I do not "
          "deny it. I confess I have no argument. Nevertheless the poor villagers knew it. "
          "The poor villagers did not know who ruled. It is truth and love. Truth and love persist.")


def test_build_profile_measures_register_and_pace():
    p = sp.build_profile(_transcript(FORMAL), name="G", source="1931.wav")
    assert p.words == len(FORMAL.split())
    assert 100 < p.wpm < 120 and p.articulation_wpm > p.wpm
    assert p.pauses_per_100w > 8 and p.pause_median_s == pytest.approx(0.6 + 0.1, abs=0.05)
    assert p.contractions_per_100w == 0
    assert {"whilst", "hence", "nevertheless", "i confess"} <= set(p.formal_markers)
    assert "poor villagers" in p.signature_phrases and "truth and love" in p.signature_phrases
    card = sp.style_card(p)
    assert "No contractions" in card and "emphatic 'do'" in card and "whilst" in card


def test_lint_flags_modern_casual_lines():
    p = sp.build_profile(_transcript(FORMAL), name="G")
    assert sp.lint_line("I do not know. It is the law of truth.", p) == []
    issues = sp.lint_line("Honestly, it's basically an amazing journey, you know.", p)
    assert any("contraction" in i for i in issues)
    assert {"modern/casual word: 'basically'", "modern/casual word: 'amazing'",
            "modern/casual word: 'journey'", "modern/casual word: 'you know'"} <= set(issues)
    long = " ".join(["word"] * 60) + "."
    assert any("too long" in i for i in sp.lint_line(long, p))


def test_delivery_clamps_and_breaks_are_few_and_spread():
    slow = sp.SpeechProfile("G", 100, 60, 90, 100, 12, 0.5, 0.7, 16, 0, 0)
    fast = sp.SpeechProfile("G", 100, 60, 260, 300, 2, 0.3, 0.4, 10, 3, 0)
    assert sp.delivery(slow, 165)["speed"] == 0.7
    assert sp.delivery(fast, 165)["speed"] == 1.2
    d = sp.delivery(slow, 165)
    text = "One. Two. Three. Four. Five, six, seven."
    out = sp.add_breaks(text, d)
    assert out.count("<break") == 3 and not out.rstrip().endswith("/>")
    assert sp.spoken_words(out) == sp.spoken_words(text) == 7
    # sentence slots spread over the line, not bunched at the start
    assert out.index("Four") < out.rindex("<break")


def test_fit_pace_stretches_toward_target(tmp_path):
    src = tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=220:d=6", str(src)], check=True)
    assert sp.measure_wpm(src, 18) == pytest.approx(180, abs=2)
    f = sp.fit_pace(src, tmp_path / "b.wav", words=18, target_wpm=120)
    assert f == pytest.approx(0.88)  # capped at -12 %
    assert sp.measure_wpm(tmp_path / "b.wav", 18) == pytest.approx(180 * 0.88, abs=3)
    assert sp.fit_pace(src, tmp_path / "c.wav", words=18, target_wpm=181) == 1.0


def test_ensure_speech_profile_caches_and_needs_archive(tmp_path):
    from verticals.encounter.stages.speech import PROFILE, TRANSCRIPT, ensure_speech_profile

    ep = tmp_path / "ep"
    assert ensure_speech_profile(ep) is None  # no archive recording -> no profile
    (ep / "guest/voice/archive").mkdir(parents=True)
    (ep / "guest/voice/archive/ref.wav").write_bytes(b"RIFF")
    calls = []

    def fake_transcribe(src, out_json):
        calls.append(src)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(_transcript(FORMAL)))

    p = ensure_speech_profile(ep, "G", transcribe=fake_transcribe)
    assert p and p.name == "G" and (ep / PROFILE).exists() and (ep / TRANSCRIPT).exists()
    assert ensure_speech_profile(ep, "G", transcribe=fake_transcribe).wpm == p.wpm
    assert len(calls) == 1  # cached


def test_script_qa_guest_speech_check():
    from verticals.encounter import checks

    p = sp.build_profile(_transcript(FORMAL), name="G")
    script = SimpleNamespace(lines=[SimpleNamespace(id="l1", speaker="anchor", text="It's great, you know."),
                                    SimpleNamespace(id="l2", speaker="guest", text="It's basically fine.")])
    found = checks.guest_speech(script, p)
    assert found and all(f.startswith("l2 guest style:") for f in found)
    assert checks.guest_speech(script, None) == []
