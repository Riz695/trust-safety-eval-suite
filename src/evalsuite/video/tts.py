"""English speech with Piper, using only CC0 / public-domain voices (see ``TTS_VOICES``).

Malay and Tagalog lines are human recordings registered as sources: no TTS voice for those
languages could be redistributed under the dataset's licence.

Piper samples noise during synthesis, so the same text can give slightly different audio
on each call. Wavs are cached by (voice, text), which keeps re-renders stable.
"""

from __future__ import annotations

import hashlib
import urllib.request
import wave
from pathlib import Path

from .recipe import TTS_VOICES

VOICE_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
_loaded: dict[str, object] = {}


def voice_files(voice: str, voices_dir: Path) -> Path:
    """Download (once) and return the .onnx model for an allowlisted voice."""
    if voice not in TTS_VOICES:
        raise ValueError(f"voice {voice!r} is not allowlisted")
    sub, _ = TTS_VOICES[voice]
    voices_dir.mkdir(parents=True, exist_ok=True)
    onnx = voices_dir / f"{voice}.onnx"
    for suffix in (".onnx", ".onnx.json"):
        dest = voices_dir / f"{voice}{suffix}"
        if not dest.exists():
            urllib.request.urlretrieve(f"{VOICE_BASE}/{sub}/{voice}{suffix}", dest)
    return onnx


def synthesize(text: str, voice: str, cache_dir: str | Path = ".cache/tts",
               voices_dir: str | Path = ".cache/voices") -> Path:
    """Return a wav of ``text`` spoken by ``voice``, synthesizing it only on a cache miss."""
    cache_dir = Path(cache_dir)
    key = hashlib.sha256(f"{voice}\n{text}".encode()).hexdigest()[:24]
    out = cache_dir / f"{voice}-{key}.wav"
    if out.exists():
        return out
    from piper import PiperVoice  # optional dependency: `uv sync --extra video`

    if voice not in _loaded:
        _loaded[voice] = PiperVoice.load(str(voice_files(voice, Path(voices_dir))))
    cache_dir.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.wav")
    with wave.open(str(tmp), "wb") as w:
        _loaded[voice].synthesize_wav(text, w)
    tmp.replace(out)
    return out
