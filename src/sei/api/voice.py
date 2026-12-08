"""Speech to text (product spec 10.1). The browser records audio and this module turns it into text through an
OpenAI-compatible `/audio/transcriptions` endpoint. It is optional: with no `STT_API_KEY` the endpoint answers 503 and the
viewer falls back to the browser's own recognition or to typing. Voice only carries instructions and questions; it plays no
part in verification."""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx

MAX_AUDIO_BYTES = 25 * 1024 * 1024


class SttError(Exception):
    """The provider failed or refused; the message is safe to show (it never contains the key)."""


@dataclass
class SttSettings:
    api_key: str | None
    base_url: str
    model: str

    @classmethod
    def from_env(cls) -> "SttSettings":
        return cls(os.environ.get("STT_API_KEY") or None,
                   os.environ.get("STT_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
                   os.environ.get("STT_MODEL", "whisper-1"))

    @property
    def configured(self) -> bool:
        return bool(self.api_key)


def transcribe(audio: bytes, filename: str, content_type: str, settings: SttSettings,
               transport: httpx.BaseTransport | None = None) -> str:
    if not settings.configured:
        raise SttError("no speech-to-text provider is configured")
    try:
        with httpx.Client(transport=transport, timeout=60) as client:
            r = client.post(f"{settings.base_url}/audio/transcriptions",
                            headers={"Authorization": f"Bearer {settings.api_key}"},
                            data={"model": settings.model, "response_format": "json"},
                            files={"file": (filename or "speech.webm", audio, content_type or "audio/webm")})
    except httpx.HTTPError as exc:
        raise SttError(f"the speech-to-text provider could not be reached: {type(exc).__name__}") from exc
    if r.status_code != 200:
        raise SttError(f"the speech-to-text provider answered {r.status_code}")
    try:
        text = str(r.json().get("text", "")).strip()
    except ValueError as exc:
        raise SttError("the speech-to-text provider returned an unreadable answer") from exc
    if not text:
        raise SttError("no speech was recognised in the recording")
    return text
