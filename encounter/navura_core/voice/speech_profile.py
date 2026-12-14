"""Guest speech profile: how a real guest actually spoke, measured from their archive recording
(spec §8 stage 8; owner request 2026-12-14: "the voice is fine but the language is more
professional than his natural tone").

Timbre comes from Seed-VC; this module covers the two other things a listener hears:
  1. WORDS: register measured from the transcript (contractions, sentence length, formal or
     archaic markers, emphatic "do", signature phrases) -> a style card for the script writer
     and `lint_line()` checks on every guest line.
  2. DELIVERY: pace and pauses measured from the word timings -> ElevenLabs `speed`
     (0.7-1.2, eleven_multilingual_v2) and `<break time="..s" />` tags (max 3 s, kept few:
     ElevenLabs warns that many breaks add artifacts) for the clean take, plus `fit_pace()`
     to nudge a finished take toward the measured words-per-minute.

Input is a transcript dict as written by `archive.transcribe(..., out_json=...)`:
{"language", "duration", "segments": [{"start","end","text","words":[{"start","end","word"}]}]}.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

CONTRACTION = re.compile(r"\b\w+'(?:t|s|re|ve|ll|d|m)\b", re.I)
EMPHATIC_DO = re.compile(r"\b(?:I|we|you|they)\s+(?:do|did)\s+(?!not\b|n't\b)[a-z]+", re.I)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
# Formal / old-fashioned markers worth keeping when the guest used them.
FORMAL_MARKERS = ("whilst", "hence", "thus", "nevertheless", "indeed", "shall", "therefore", "even so",
                  "i confess", "i venture", "i fear", "i dare say", "upon", "amongst", "therein",
                  "thereby", "wherein", "i do not", "it is", "i am", "avail", "verily", "alas")
# Modern or casual words a historical / formal guest should not use (lint).
MODERN_WORDS = ("okay", "ok", "awesome", "basically", "actually", "literally", "super", "cool", "guys",
                "stuff", "kind of", "sort of", "you know", "like,", "gonna", "wanna", "yeah", "totally",
                "amazing", "folks", "hey", "impact", "leverage", "journey", "mindset", "passionate",
                "game-changer", "at the end of the day", "honestly")
STOP = set("the a an and or of to in is it that this i you he she we they his her my our your be was were "
           "are am as at by for from on with not do does did have has had which who what so but if then "
           "there their them me him us all can will would could should may might must".split())
PAUSE_MIN_S = 0.30   # a gap between words this long counts as a pause
MAX_BREAKS_PER_LINE = 3


@dataclass
class SpeechProfile:
    name: str
    words: int
    speaking_s: float
    wpm: float                    # words per minute over the spoken span, pauses included
    articulation_wpm: float       # words per minute with pauses removed
    pauses_per_100w: float
    pause_median_s: float
    pause_p75_s: float
    sentence_words_mean: float
    contractions_per_100w: float
    emphatic_do_per_100w: float
    formal_markers: list[str] = field(default_factory=list)
    signature_phrases: list[str] = field(default_factory=list)
    source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SpeechProfile":
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})

    def save(self, path: Path | str) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2) + "\n")
        return path


def _words(transcript: dict[str, Any]) -> list[dict[str, Any]]:
    return [w for s in transcript.get("segments", []) for w in (s.get("words") or [])]


def _text(transcript: dict[str, Any]) -> str:
    return " ".join(s.get("text", "").strip() for s in transcript.get("segments", [])).strip()


def _pct(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


def _ngrams(text: str, n: int) -> Counter:
    """n-grams inside one clause (never across punctuation) that start and end on a content word."""
    out: Counter = Counter()
    for clause in re.split(r"[.,;:!?]+", text.lower()):
        toks = re.findall(r"[a-z']+", clause)
        for i in range(len(toks) - n + 1):
            g = tuple(toks[i:i + n])
            if g[0] not in STOP and g[-1] not in STOP:
                out[g] += 1
    return out


def build_profile(transcript: dict[str, Any], name: str = "guest", source: str = "") -> SpeechProfile:
    words = _words(transcript)
    text = _text(transcript)
    n = len(words) or len(text.split())
    span = (words[-1]["end"] - words[0]["start"]) if words else float(transcript.get("duration") or 0.0)
    gaps = [b["start"] - a["end"] for a, b in zip(words, words[1:])]
    pauses = [g for g in gaps if g >= PAUSE_MIN_S]
    spoken = max(1e-6, span - sum(pauses))
    sentences = [s for s in SENTENCE_END.split(text) if s.strip()]
    low = text.lower()
    per100 = lambda c: round(100.0 * c / max(1, n), 2)  # noqa: E731
    sig = [" ".join(g) for g, c in (_ngrams(text, 3) + _ngrams(text, 2)).most_common(40) if c >= 2][:10]
    return SpeechProfile(
        name=name, words=n, speaking_s=round(span, 2),
        wpm=round(60.0 * n / max(1e-6, span), 1),
        articulation_wpm=round(60.0 * n / spoken, 1),
        pauses_per_100w=per100(len(pauses)),
        pause_median_s=round(_pct(pauses, 0.5), 2), pause_p75_s=round(_pct(pauses, 0.75), 2),
        sentence_words_mean=round(sum(len(s.split()) for s in sentences) / max(1, len(sentences)), 1),
        contractions_per_100w=per100(len(CONTRACTION.findall(text))),
        emphatic_do_per_100w=per100(len(EMPHATIC_DO.findall(text))),
        formal_markers=[m for m in FORMAL_MARKERS if re.search(rf"\b{re.escape(m)}\b", low)],
        signature_phrases=sig, source=source)


def load_profile(path: Path | str) -> SpeechProfile:
    return SpeechProfile.from_dict(json.loads(Path(path).read_text()))


# ---- 1. words: style card + lint ---------------------------------------------------------

def style_card(p: SpeechProfile) -> str:
    """Plain-language guidance for whoever writes the guest's lines (Claude task, §14.1)."""
    rules = [f"Write {p.name}'s lines the way {p.name} really spoke (measured from {p.source or 'the archive recording'})."]
    if p.contractions_per_100w < 0.5:
        rules.append("No contractions: 'I do not', 'it is', 'I am', never 'don't', 'it's', 'I'm'.")
    rules.append(f"Sentences average about {p.sentence_words_mean:.0f} words; mix short plain statements "
                 "with an occasional longer reflective one. No crisp media sound bites.")
    if p.emphatic_do_per_100w >= 0.2:
        rules.append("Use the emphatic 'do' now and then: 'I do feel', 'I do believe'.")
    if p.formal_markers:
        rules.append("Keep the register he used; words from the recording: " + ", ".join(p.formal_markers[:10]) + ".")
    if p.signature_phrases:
        rules.append("Echo his habits of phrase, never as famous quotes: " + "; ".join(p.signature_phrases[:6]) + ".")
    rules.append("Humble and concrete: answer with a small real example or memory rather than a slogan. "
                 "No modern business or media words (journey, impact, mindset, amazing, basically).")
    rules.append(f"Delivery: about {p.wpm:.0f} words per minute with pauses; a pause roughly every "
                 f"{100 / max(1e-6, p.pauses_per_100w):.0f} words, typically {p.pause_median_s:.1f} s.")
    return "\n".join(f"- {r}" for r in rules)


def lint_line(text: str, p: SpeechProfile) -> list[str]:
    """Problems in one guest line against the profile (empty list = fine)."""
    issues = []
    low = f" {text.lower()} "
    if p.contractions_per_100w < 0.5:
        cs = CONTRACTION.findall(text)
        if cs:
            issues.append(f"contraction(s) he would not use: {', '.join(cs)}")
    for w in MODERN_WORDS:
        if re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", low):
            issues.append(f"modern/casual word: '{w}'")
    for s in SENTENCE_END.split(text):
        if len(s.split()) > 2.2 * max(8.0, p.sentence_words_mean):
            issues.append(f"sentence too long for him ({len(s.split())} words): '{s[:40]}...'")
    return issues


# ---- 2. delivery: speed, breaks, pace fit -------------------------------------------------

def delivery(p: SpeechProfile, clean_wpm: float | None = None) -> dict[str, Any]:
    """ElevenLabs settings for the clean take. `clean_wpm`: the clean voice's measured pace at
    speed 1.0 (pauses included); without it, assume a typical 150 wpm."""
    base = clean_wpm or 150.0
    # `speed` sets how fast words come out; pauses come from break tags, so match the guest's
    # articulation rate (pauses removed) against the clean voice's (~12 % above its overall wpm).
    speed = max(0.7, min(1.2, round(p.articulation_wpm / max(1.0, base * 1.12), 2)))
    return {"speed": speed,
            "comma_break_s": round(min(1.2, max(0.25, p.pause_median_s * 0.8)), 2),
            "sentence_break_s": round(min(2.0, max(0.45, p.pause_p75_s)), 2),
            "max_breaks": MAX_BREAKS_PER_LINE}


def add_breaks(text: str, d: dict[str, Any]) -> str:
    """Insert up to `max_breaks` break tags: sentence ends first, then commas/semicolons,
    never at the very end. Existing '...' becomes a sentence-length break."""
    text = re.sub(r"\s*\.\.\.\s*", " ... ", text).strip()
    slots: list[tuple[int, int, float]] = []  # (priority, position, seconds)
    for m in re.finditer(r"(\.\.\.|[.!?])\s+(?=\S)", text):
        slots.append((0, m.end(), d["sentence_break_s"]))
    for m in re.finditer(r"[,;:]\s+(?=\S)", text):
        slots.append((1, m.end(), d["comma_break_s"]))
    k = d.get("max_breaks", MAX_BREAKS_PER_LINE)
    picked: list[tuple[int, int, float]] = []
    for prio in (0, 1):  # sentence ends first, then commas; spread evenly over the line
        group = sorted(s for s in slots if s[0] == prio)
        need = k - len(picked)
        if need <= 0 or not group:
            continue
        if len(group) <= need:
            picked += group
        else:
            step = len(group) / need
            picked += [group[int(step * i + step / 2)] for i in range(need)]
    chosen = sorted(picked, key=lambda s: s[1], reverse=True)
    for _, pos, secs in chosen:
        text = text[:pos] + f'<break time="{secs:.2f}s" /> ' + text[pos:]
    return text.replace(" ... ", "... ")


def measure_wpm(wav: Path | str, words: int) -> float:
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                "csv=p=0", str(wav)], capture_output=True, text=True, check=True).stdout)
    return 60.0 * words / max(1e-6, dur)


def fit_pace(src: Path | str, dst: Path | str, *, words: int, target_wpm: float,
             max_change: float = 0.12) -> float:
    """Time-stretch a take toward `target_wpm` (pitch kept, ffmpeg atempo), at most ±12 % so the
    voice stays natural. Returns the tempo factor used (1.0 = untouched copy)."""
    now = measure_wpm(src, words)
    factor = max(1 - max_change, min(1 + max_change, target_wpm / max(1e-6, now)))
    factor = 1.0 if abs(factor - 1.0) < 0.02 else round(factor, 3)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", f"atempo={factor}", str(dst)], check=True)
    return factor


def spoken_words(text: str) -> int:
    """Word count of a line with break tags and punctuation removed."""
    return len(re.findall(r"[A-Za-z0-9']+", re.sub(r"<[^>]+>", " ", text)))
