"""Pluggable services behind the API, plus the upload rules and the transcriber.

Gates, the Claude task queue, Manual tasks and the graph are M3's (`navura_core.gates`,
`claude_queue`, `manual_tasks`, `graph_runtime`), adapted for the API in
`web/api/graph_services.py`; that is the only implementation. Tests may pass other objects
with the same methods to `create_app(services=Services(...))`.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from navura_core.contract import Transcript
from navura_core.db import register_schema
from web.api.errors import ApiException

register_schema(
    "api_services",
    """
    CREATE TABLE IF NOT EXISTS api_idempotency (
      key TEXT PRIMARY KEY, method TEXT NOT NULL, path TEXT NOT NULL, status INTEGER NOT NULL,
      body TEXT NOT NULL, created_at TEXT NOT NULL
    );
    """,
)

# ---- protocols -----------------------------------------------


class GraphRunner(Protocol):
    def start(self, episode_id: str) -> None: ...
    def run(self, episode_id: str) -> None: ...
    def resume(self, episode_id: str, kind: str, value: dict[str, Any]) -> None: ...


class Transcriber(Protocol):
    def transcribe(self, path: Path, language: str | None = None) -> Transcript: ...


# ---- defaults ------------------------------------------------------------------------


class FasterWhisperTranscriber:
    """faster-whisper on the Mac (§14.4 /transcribe). The model loads on first use."""

    def __init__(self, model: str = "small"):
        self.model_name = model
        self._model = None
        self._lock = threading.Lock()

    def transcribe(self, path: Path, language: str | None = None) -> Transcript:
        try:
            from faster_whisper import WhisperModel  # noqa: PLC0415 - heavy import, on demand
        except ImportError as e:
            raise ApiException(503, "transcriber_unavailable", "faster-whisper is not installed") from e
        with self._lock:
            if self._model is None:
                self._model = WhisperModel(self.model_name, device="cpu", compute_type="int8")
            segments, info = self._model.transcribe(str(path), language=language, vad_filter=True)
            text = " ".join(s.text.strip() for s in segments).strip()
        return Transcript(text=text, language=getattr(info, "language", language))


UPLOAD_TYPES = {".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
                ".pdf": "doc", ".txt": "doc", ".md": "doc", ".docx": "doc",
                ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".webm": "audio", ".ogg": "audio",
                ".mp4": "video", ".mov": "video"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024


def safe_filename(name: str) -> str:
    base = Path(name.replace("\\", "/")).name
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._") or "upload"
    return base[:120]


def check_upload(name: str, size: int, max_bytes: int = MAX_UPLOAD_BYTES) -> str:
    ext = Path(name).suffix.lower()
    if ext not in UPLOAD_TYPES:
        raise ApiException(415, "unsupported_type", f"{ext or 'no extension'} files are not accepted",
                           hint="images, PDFs, docs, audio or video only")
    if size > max_bytes:
        raise ApiException(413, "too_large", f"{name} is over {max_bytes // (1024 * 1024)} MB")
    return safe_filename(name)


@dataclass
class Services:
    gates: Any
    claude_tasks: Any
    manual_tasks: Any
    graph: Any
    transcriber: Any = field(default_factory=FasterWhisperTranscriber)
