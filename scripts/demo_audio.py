"""Add the explorer's "Read aloud" speech to the recorded demo MP4.

Playwright records video only, so record_demo.mjs logs every speechSynthesis.speak and
.cancel the page makes (SPEECH_LOG=<file>.json). This script speaks the same lines with a
Piper voice, places each clip where the browser would have played it, and muxes the track
into the MP4. The voice stands in for whatever voice a viewer's browser would use.

Usage:
    uv run python scripts/demo_audio.py <speech_log.json> <in.mp4> <out.mp4>
"""

from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VOICE = "en_US-joe-medium"


@dataclass
class Clip:
    text: str
    start: float
    length: float


def schedule(events: list[dict], durations: dict[str, float]) -> list[Clip]:
    """Replay speechSynthesis queue semantics.

    speak() queues a line: it starts when it was called or when the previous line ends,
    whichever is later. cancel() cuts the line that is playing and empties the queue.
    """
    clips: list[Clip] = []
    queue_end = 0.0
    for e in sorted(events, key=lambda e: e["t"]):
        t = e["t"]
        if e["type"] == "cancel":
            kept = []
            for c in clips:
                if c.start >= t:
                    continue  # still waiting in the queue: never heard
                kept.append(Clip(c.text, c.start, min(c.length, t - c.start)))
            clips = kept
            queue_end = t
        else:
            start = max(t, queue_end)
            clips.append(Clip(e["text"], start, durations[e["text"]]))
            queue_end = start + durations[e["text"]]
    return clips


def main() -> None:
    log, src, out = (Path(a) for a in sys.argv[1:4])
    sys.path.insert(0, str(ROOT / "src"))
    from evalsuite.video.ffmpeg import ffmpeg_exe, probe
    from evalsuite.video.tts import synthesize

    events = json.loads(log.read_text())
    wavs = {e["text"]: synthesize(e["text"], VOICE, cache_dir=ROOT / ".cache/tts",
                                  voices_dir=ROOT / ".cache/voices")
            for e in events if e["type"] == "speak"}
    clips = schedule(events, {t: probe(w).duration for t, w in wavs.items()})
    if not clips:
        sys.exit("no speech in the log")
    args, chains = [ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(src)], []
    for i, c in enumerate(clips, start=1):
        args += ["-i", str(wavs[c.text])]
        ms = int(c.start * 1000)
        chains.append(f"[{i}:a]atrim=0:{c.length:.3f},adelay={ms}|{ms}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(1, len(clips) + 1))
    graph = ";".join(chains) + f";{mix}amix=inputs={len(clips)}:normalize=0,apad[aout]"
    args += ["-filter_complex", graph, "-map", "0:v", "-map", "[aout]", "-c:v", "copy",
             "-c:a", "aac", "-b:a", "96k", "-shortest", "-movflags", "+faststart", str(out)]
    subprocess.run(args, check=True)
    print(f"wrote {out}: {len(clips)} spoken clips")


if __name__ == "__main__":
    main()
