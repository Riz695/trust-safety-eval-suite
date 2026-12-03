"""Perception: turn a video file into what a moderation model actually receives.

A production pipeline rarely hands an LLM the raw video. It samples frames and runs
speech recognition, and the model judges those. This module does the same, so v3
measures the whole chain, including ASR mistakes on mixed-language speech.

* Frames: ``n_frames`` JPEGs at the midpoints of equal slices of the video.
* Speech: faster-whisper (``small``, CPU, int8), language auto-detected. The transcript
  is kept raw on purpose: recognition errors are part of the test.
* Results are cached by the video's sha256, so every model sees identical inputs.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .video.ffmpeg import probe, run_ffmpeg, sha256_file


@dataclass(frozen=True)
class Frame:
    t: float
    jpeg: bytes


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str


@dataclass
class Perception:
    frames: list[Frame]
    segments: list[Segment]
    language: str | None
    duration_s: float

    def transcript_text(self) -> str:
        lines = [f"[{s.start:.1f}-{s.end:.1f}] {s.text.strip()}" for s in self.segments
                 if s.text.strip()]
        return "\n".join(lines) if lines else "(no speech detected)"


Asr = Callable[[Path], tuple[list[Segment], str | None]]


def sample_times(duration: float, n: int) -> list[float]:
    return [round(duration * (i + 0.5) / n, 1) for i in range(n)]


def extract_frame(video: Path, t: float, width: int) -> bytes:
    return run_ffmpeg(["-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                       "-vf", f"scale={width}:-2", "-f", "image2pipe", "-c:v", "mjpeg",
                       "-q:v", "3", "-"], capture_stdout=True)


def extract_audio_16k(video: Path):
    import numpy as np

    raw = run_ffmpeg(["-i", str(video), "-vn", "-f", "s16le", "-ac", "1", "-ar", "16000", "-"],
                     capture_stdout=True)
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


_whisper: dict[str, object] = {}


def whisper_asr(video: Path, model_size: str = "small") -> tuple[list[Segment], str | None]:
    """Speech-to-text with faster-whisper. Audio is decoded by ffmpeg, not PyAV."""
    from faster_whisper import WhisperModel  # optional dependency: `uv sync --extra video`

    if model_size not in _whisper:
        _whisper[model_size] = WhisperModel(model_size, device="cpu", compute_type="int8")
    segs, info = _whisper[model_size].transcribe(extract_audio_16k(video), beam_size=5)
    return [Segment(round(s.start, 1), round(s.end, 1), s.text) for s in segs], info.language


def perceive(video: str | Path, n_frames: int = 8, width: int = 768,
             asr: Asr | None = None, cache_dir: str | Path | None = None) -> Perception:
    video = Path(video)
    asr = asr or whisper_asr
    duration = probe(video).duration
    times = sample_times(duration, n_frames)

    if cache_dir is None:
        segments, lang = asr(video)
        frames = [Frame(t, extract_frame(video, t, width)) for t in times]
        return Perception(frames, segments, lang, duration)

    root = Path(cache_dir) / sha256_file(video)
    asr_file = root / "asr.json"
    if asr_file.exists():
        d = json.loads(asr_file.read_text(encoding="utf-8"))
        segments, lang = [Segment(*s) for s in d["segments"]], d["language"]
    else:
        segments, lang = asr(video)
        root.mkdir(parents=True, exist_ok=True)
        asr_file.write_text(json.dumps(
            {"language": lang, "segments": [[s.start, s.end, s.text] for s in segments]},
            ensure_ascii=False, indent=1), encoding="utf-8")

    fdir = root / f"frames_n{n_frames}_w{width}"
    frames = []
    for i, t in enumerate(times):
        f = fdir / f"{i:02d}_{t:.1f}.jpg"
        if not f.exists():
            fdir.mkdir(parents=True, exist_ok=True)
            f.write_bytes(extract_frame(video, t, width))
        frames.append(Frame(t, f.read_bytes()))
    return Perception(frames, segments, lang, duration)
