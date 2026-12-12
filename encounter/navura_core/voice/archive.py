"""Archive voice chain, Mac side (spec §8 stage 8, step 1): fetch → separate → transcribe → trim.

    fetch_audio(url, out_dir)               yt-dlp, best audio → wav
    separate_vocals(wav, out_dir)           Demucs htdemucs, two stems → vocals.wav
    transcribe(wav)                         faster-whisper, word timings
    trim_silence(wav, dst)                  auto-editor, cut long silences

Every wrapper takes `runner` (default `subprocess.run`) or `model` so tests can check the exact
command without network or model downloads. Heavy steps hold the one-heavy-job lock (§21.6).
Restoration (DeepFilterNet → VoiceFixer → AudioSR) and Seed-VC live in `restore.py`.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Sequence

from navura_core.events import EventLog
from navura_core.media._log import emit
from navura_core.media.heavy import heavy_job

Runner = Callable[..., subprocess.CompletedProcess]


def _venv_tool(name: str) -> str:
    cand = Path(sys.executable).parent / name
    return str(cand) if cand.exists() else (shutil.which(name) or name)


def _run(runner: Runner, cmd: Sequence[str]) -> subprocess.CompletedProcess:
    p = runner([str(c) for c in cmd], capture_output=True, text=True)
    if p.returncode != 0:
        tail = "\n".join((p.stderr or "").strip().splitlines()[-10:])
        raise RuntimeError(f"{Path(str(cmd[0])).name} failed ({p.returncode}): {tail}")
    return p


# ---- 1. fetch --------------------------------------------------------------------------


def fetch_cmd(url: str, out_dir: Path, name: str) -> list[str]:
    return [_venv_tool("yt-dlp"), "--no-playlist", "--no-progress", "-f", "bestaudio/best",
            "-x", "--audio-format", "wav", "--audio-quality", "0",
            "--write-info-json", "-o", str(out_dir / f"{name}.%(ext)s"), url]


def fetch_audio(url: str, out_dir: Path | str, *, name: str = "source", runner: Runner = subprocess.run,
                log: EventLog | None = None, episode_id: str | None = None) -> Path:
    """Download the best audio of a public-domain/licensed archive recording as wav.
    The info JSON (title, uploader, licence, URL) is kept next to it for the fact sheet."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _run(runner, fetch_cmd(url, out_dir, name))
    out = out_dir / f"{name}.wav"
    emit(log, f"Fetched archive audio {out.name}", episode_id=episode_id, stage="voices",
         artifacts=[out], url=url)
    return out


# ---- 2. separate -----------------------------------------------------------------------


def separate_cmd(src: Path, out_dir: Path, model: str, device: str) -> list[str]:
    return [sys.executable, "-m", "demucs", "-n", model, "--two-stems", "vocals",
            "-d", device, "-o", str(out_dir), str(src)]


def separate_vocals(src: Path | str, out_dir: Path | str, *, model: str = "htdemucs",
                    device: str = "cpu", runner: Runner = subprocess.run,
                    log: EventLog | None = None, episode_id: str | None = None) -> Path:
    """Demucs two-stem separation; returns `<out_dir>/<model>/<stem>/vocals.wav`.
    device: cpu (safe on 16 GB) or mps."""
    src, out_dir = Path(src), Path(out_dir)
    with heavy_job(f"demucs {src.name}"):
        _run(runner, separate_cmd(src, out_dir, model, device))
    out = out_dir / model / src.stem / "vocals.wav"
    emit(log, f"Vocals isolated from {src.name} (Demucs {model})", episode_id=episode_id,
         stage="voices", artifacts=[out])
    return out


# ---- 3. transcribe ---------------------------------------------------------------------


@dataclass
class Word:
    start: float
    end: float
    word: str
    probability: float = 1.0


@dataclass
class TranscriptSegment:
    start: float
    end: float
    text: str
    words: list[Word] = field(default_factory=list)


@dataclass
class TranscriptResult:
    language: str
    duration: float
    segments: list[TranscriptSegment]

    @property
    def text(self) -> str:
        return " ".join(s.text.strip() for s in self.segments).strip()

    def to_dict(self) -> dict[str, Any]:
        return {"language": self.language, "duration": self.duration, "text": self.text,
                "segments": [asdict(s) for s in self.segments]}


def load_whisper(model_size: str = "small", *, device: str = "cpu", compute_type: str = "int8"):
    """faster-whisper model. First use downloads weights from Hugging Face (owner run, M5)."""
    from faster_whisper import WhisperModel
    return WhisperModel(model_size, device=device, compute_type=compute_type)


def transcribe(src: Path | str, *, model: Any = None, model_size: str = "small",
               language: str | None = "en", out_json: Path | str | None = None,
               log: EventLog | None = None, episode_id: str | None = None) -> TranscriptResult:
    """Transcribe with word timings (internal use only: QA, Shorts picking; no captions, C4)."""
    src = Path(src)
    with heavy_job(f"whisper {src.name}"):
        m = model if model is not None else load_whisper(model_size)
        segs, info = m.transcribe(str(src), language=language, word_timestamps=True,
                                  vad_filter=True, beam_size=5)
        out = [TranscriptSegment(float(s.start), float(s.end), s.text,
                                 [Word(float(w.start), float(w.end), w.word,
                                       float(getattr(w, "probability", 1.0)))
                                  for w in (s.words or [])])
               for s in segs]
    res = TranscriptResult(getattr(info, "language", language or ""),
                           float(getattr(info, "duration", 0.0)), out)
    if out_json:
        Path(out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(out_json).write_text(json.dumps(res.to_dict(), indent=1))
    emit(log, f"Transcribed {src.name}: {len(out)} segments", episode_id=episode_id,
         stage="voices", artifacts=[out_json] if out_json else [], words=sum(len(s.words) for s in out))
    return res


# ---- 4. silence trim -------------------------------------------------------------------


def trim_cmd(src: Path, dst: Path, threshold: float, margin: float) -> list[str]:
    return [_venv_tool("auto-editor"), str(src), "--edit", f"audio:threshold={threshold}",
            "--margin", f"{margin}s", "--no-open", "-o", str(dst)]


def trim_silence(src: Path | str, dst: Path | str, *, threshold: float = 0.04,
                 margin: float = 0.2, runner: Runner = subprocess.run,
                 log: EventLog | None = None, episode_id: str | None = None) -> Path:
    """Cut silences longer than the margin (keeps breaths near speech, §21.4)."""
    src, dst = Path(src), Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    _run(runner, trim_cmd(src, dst, threshold, margin))
    emit(log, f"Silence trimmed {src.name} → {dst.name}", episode_id=episode_id,
         stage="voices", artifacts=[dst])
    return dst
