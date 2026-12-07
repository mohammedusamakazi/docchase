"""Local speech-to-text for WhatsApp voice notes (faster-whisper; optional install).

Audio never leaves the machine. If the optional package is missing, voice notes go to a person.
"""

from __future__ import annotations

import io
from functools import lru_cache
from typing import Any


class SpeechUnavailable(RuntimeError):
    pass


@lru_cache
def _model(size: str) -> Any:
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise SpeechUnavailable("voice notes need requirements-voice.txt installed") from exc
    return WhisperModel(size, device="cpu", compute_type="int8")


def transcribe(audio: bytes, size: str = "small") -> tuple[str, str]:
    """Returns (text, detected language code)."""
    segments, info = _model(size).transcribe(io.BytesIO(audio), vad_filter=True)
    return " ".join(segment.text.strip() for segment in segments), str(info.language)
