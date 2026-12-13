"""ElevenLabs client wrapper (spec C1, §14.1, §23.1): credits check, request queue, cost events.

Plain `httpx` against the public REST API so tests use an `httpx.MockTransport` and
no real call is ever made from tests. The real call starts in M5 with the owner.

- `credits_left()` reads `/v1/user/subscription` (cached 5 min).
- A semaphore queues requests at the plan's concurrency limit, so extra requests wait
  here instead of being rejected by ElevenLabs.
- 429 / 5xx / network errors retry with exponential backoff.
- Every successful TTS call writes a `cost.voice` event (characters and USD).
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from navura_core.artifacts import atomic_write_bytes
from navura_core.cost_ledger import CostLedger
from navura_core.security import env_float, env_int

API = "https://api.elevenlabs.io"
# Concurrency per tier (ElevenLabs docs, Dec 2026). Overridden by ELEVENLABS_CONCURRENCY.
TIER_CONCURRENCY = {"free": 2, "starter": 3, "creator": 5, "pro": 10, "scale": 15, "business": 15}
# Starter: $5 for 30,000 credits (1 credit = 1 character for multilingual v2). ELEVENLABS_USD_PER_CHAR overrides.
DEFAULT_USD_PER_CHAR = 5.0 / 30000


class ElevenLabsError(RuntimeError):
    pass


class NotEnoughCredits(ElevenLabsError):
    pass


class ElevenLabsClient:
    def __init__(self, api_key: str | None, *, ledger: CostLedger | None = None,
                 transport: httpx.BaseTransport | None = None, concurrency: int | None = None,
                 usd_per_char: float = DEFAULT_USD_PER_CHAR, retries: int = 4, backoff_s: float = 1.0,
                 timeout_s: float = 60.0, sleep: Callable[[float], None] = time.sleep):
        self.api_key = api_key
        self.ledger = ledger
        self.usd_per_char = usd_per_char
        self.retries = retries
        self.backoff_s = backoff_s
        self.sleep = sleep
        self._http = httpx.Client(base_url=API, transport=transport, timeout=timeout_s)
        self._fixed_concurrency = concurrency
        self._sem: threading.BoundedSemaphore | None = None
        self._sem_lock = threading.Lock()
        self._sub: dict[str, Any] | None = None
        self._sub_at = 0.0

    @classmethod
    def from_env(cls, env: dict[str, str], **kw: Any) -> "ElevenLabsClient":
        conc = env_int(env, "ELEVENLABS_CONCURRENCY", 0) or None
        return cls(env.get("ELEVENLABS_API_KEY"), concurrency=conc,
                   usd_per_char=env_float(env, "ELEVENLABS_USD_PER_CHAR", DEFAULT_USD_PER_CHAR), **kw)

    # ---- HTTP with retries -------------------------------------------------------

    def _request(self, method: str, path: str, **kw: Any) -> httpx.Response:
        if not self.api_key:
            raise ElevenLabsError("ELEVENLABS_API_KEY missing")
        headers = {"xi-api-key": self.api_key, **kw.pop("headers", {})}
        last: str = ""
        for attempt in range(self.retries + 1):
            try:
                r = self._http.request(method, path, headers=headers, **kw)
            except httpx.HTTPError as e:
                last = f"network: {type(e).__name__}"
            else:
                if r.status_code < 400:
                    return r
                if r.status_code not in (429, 500, 502, 503, 504):
                    raise ElevenLabsError(f"HTTP {r.status_code}: {self._detail(r)}")
                last = f"HTTP {r.status_code}"
                ra = r.headers.get("retry-after")
                if ra and ra.isdigit() and attempt < self.retries:
                    self.sleep(float(ra))
                    continue
            if attempt < self.retries:
                self.sleep(self.backoff_s * (2 ** attempt))
        raise ElevenLabsError(f"gave up after {self.retries + 1} tries ({last})")

    def _detail(self, r: httpx.Response) -> str:
        try:
            d = r.json().get("detail")
            msg = d.get("message") if isinstance(d, dict) else str(d)
        except ValueError:
            msg = r.text
        return (msg or "")[:200].replace(self.api_key or "\x00", "<key>")

    # ---- subscription / credits -------------------------------------------------

    def subscription(self, max_age_s: float = 300) -> dict[str, Any]:
        if self._sub is None or time.monotonic() - self._sub_at > max_age_s:
            self._sub = self._request("GET", "/v1/user/subscription").json()
            self._sub_at = time.monotonic()
        return self._sub

    def credits_left(self) -> int:
        s = self.subscription()
        return int(s.get("character_limit", 0)) - int(s.get("character_count", 0))

    def concurrency(self) -> int:
        if self._fixed_concurrency:
            return self._fixed_concurrency
        try:
            tier = str(self.subscription().get("tier", "starter")).lower()
        except ElevenLabsError:
            tier = "starter"
        return next((v for k, v in TIER_CONCURRENCY.items() if tier.startswith(k)), 2)

    def _slots(self) -> threading.BoundedSemaphore:
        with self._sem_lock:
            if self._sem is None:
                self._sem = threading.BoundedSemaphore(self.concurrency())
            return self._sem

    # ---- calls -------------------------------------------------------------------

    def tts(self, voice_id: str, text: str, out_path: Path, *, episode_id: str | None = None,
            model_id: str = "eleven_multilingual_v2", output_format: str = "mp3_44100_128",
            voice_settings: dict[str, Any] | None = None, correlation_id: str | None = None) -> Path:
        """Text to speech -> `out_path` (atomic). Checks credits first; logs `cost.voice`."""
        chars = len(text)
        left = self.credits_left()
        if chars > left:
            raise NotEnoughCredits(f"{chars} characters needed, {left} credits left")
        body: dict[str, Any] = {"text": text, "model_id": model_id}
        if voice_settings:
            body["voice_settings"] = voice_settings
        with self._slots():
            r = self._request("POST", f"/v1/text-to-speech/{voice_id}", params={"output_format": output_format},
                              json=body, headers={"accept": "audio/mpeg"})
        atomic_write_bytes(out_path, r.content)
        if self._sub is not None:  # keep the cached count honest between refreshes
            self._sub["character_count"] = int(self._sub.get("character_count", 0)) + chars
        if self.ledger:
            self.ledger.record_voice(episode_id, characters=chars, usd=chars * self.usd_per_char,
                                     voice_id=voice_id, correlation_id=correlation_id)
        return out_path

    def design_voice(self, description: str, text: str, *, episode_id: str | None = None,
                     correlation_id: str | None = None, model_id: str = "eleven_multilingual_ttv_v2",
                     options: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Voice Design previews (§8 stage 8, guest with no recordings). Returns
        [{generated_voice_id, audio_base_64, ...}]. `text` must be 100-1000 characters.
        Logs `cost.voice` for the preview text (ElevenLabs bills preview generation by characters).
        Endpoint checked against the live docs 2026-12-13: POST /v1/text-to-voice/design
        (model_id eleven_multilingual_ttv_v2 | eleven_ttv_v3; `options` passes loudness, seed,
        guidance_scale, etc.)."""
        if not 100 <= len(text) <= 1000:
            raise ElevenLabsError("voice design text must be 100-1000 characters")
        chars = len(text)
        left = self.credits_left()
        if chars > left:
            raise NotEnoughCredits(f"{chars} characters needed, {left} credits left")
        with self._slots():
            r = self._request("POST", "/v1/text-to-voice/design",
                              json={"voice_description": description, "text": text,
                                    "model_id": model_id, **(options or {})})
        previews = r.json().get("previews") or []
        if self.ledger:
            self.ledger.record_voice(episode_id, characters=chars, usd=chars * self.usd_per_char,
                                     voice_id="voice_design_preview", correlation_id=correlation_id)
        return previews

    def save_designed_voice(self, name: str, description: str, generated_voice_id: str) -> str:
        """Keep a Voice Design preview as a voice in the library; returns its voice_id (no charge)."""
        r = self._request("POST", "/v1/text-to-voice",
                          json={"voice_name": name, "voice_description": description,
                                "generated_voice_id": generated_voice_id})
        vid = r.json().get("voice_id")
        if not vid:
            raise ElevenLabsError("voice design save returned no voice_id")
        return vid

    def health(self) -> tuple[bool, str, int | None]:
        """(ok, detail, credits_left) for /health. Never raises."""
        if not self.api_key:
            return False, "ELEVENLABS_API_KEY missing", None
        try:
            left = self.credits_left()
            return True, f"key valid, {left} credits left", left
        except ElevenLabsError as e:
            return False, str(e)[:200], None

    def close(self) -> None:
        self._http.close()
