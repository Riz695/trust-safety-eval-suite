"""Thin helpers around the static ffmpeg binary shipped by ``imageio-ffmpeg``.

No system ffmpeg or ffprobe is needed: probing parses ``ffmpeg -i`` output.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


def ffmpeg_exe() -> str:
    import imageio_ffmpeg  # optional dependency: `uv sync --extra video`

    return imageio_ffmpeg.get_ffmpeg_exe()


def run_ffmpeg(args: list[str], capture_stdout: bool = False) -> bytes:
    cmd = [ffmpeg_exe(), "-nostdin", "-hide_banner", "-loglevel", "error", *args]
    res = subprocess.run(cmd, capture_output=True)
    if res.returncode != 0:
        tail = res.stderr.decode("utf-8", "replace").strip()[-800:]
        raise RuntimeError(f"ffmpeg failed ({res.returncode}): {tail}")
    return res.stdout if capture_stdout else b""


@dataclass(frozen=True)
class ProbeInfo:
    width: int | None
    height: int | None
    duration: float
    vcodec: str | None
    acodec: str | None


_DUR = re.compile(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)")
_VID = re.compile(r"Stream #.*?Video: (\w+).*?(\d{2,5})x(\d{2,5})[ ,]")
_AUD = re.compile(r"Stream #.*?Audio: (\w+)")


def probe(path: str | Path) -> ProbeInfo:
    res = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True)
    text = res.stderr.decode("utf-8", "replace")
    d = _DUR.search(text)
    if not d:
        raise RuntimeError(f"cannot probe {path}: {text.strip()[-300:]}")
    duration = int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3])
    v, a = _VID.search(text), _AUD.search(text)
    return ProbeInfo(
        width=int(v[2]) if v else None,
        height=int(v[3]) if v else None,
        duration=duration,
        vcodec=v[1] if v else None,
        acodec=a[1] if a else None,
    )


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()
