"""Render a recipe into a 720x1280 H.264/AAC MP4 with ffmpeg.

* The background is a colour or a registered clip, scaled to cover the vertical frame,
  centre-cropped and looped to the recipe's duration.
* Overlays are burned in with ``drawtext`` from a bundled OFL font. Text goes through a
  text file with expansion off, so quotes, colons, ``%`` and backslashes render literally.
* Speech lines are placed with ``adelay`` and mixed over silence; there is always an audio
  track, as on a real upload.
* Bit-exact flags and stripped metadata make the same inputs give the same bytes on the
  same ffmpeg build. The published sha256 values come from the reference build.
"""

from __future__ import annotations

import shutil
import tempfile
import textwrap
from pathlib import Path

from .ffmpeg import run_ffmpeg, sha256_file
from .recipe import Overlay, Recipe

WIDTH, HEIGHT, FPS, SAMPLE_RATE = 720, 1280, 30, 48000
DEFAULT_FONT = Path(__file__).parent / "fonts" / "NotoSans-Bold.ttf"
_Y = {"top": "h*0.10", "center": "(h-text_h)/2", "bottom": "h*0.80-text_h"}


def _wrap(o: Overlay) -> str:
    chars = max(8, int((WIDTH - 80) / (o.size * 0.5)))
    lines = []
    for para in o.text.splitlines() or [""]:
        lines.extend(textwrap.wrap(para, chars) or [""])
    return "\n".join(lines)


def _drawtext(o: Overlay, textfile: Path, font: Path) -> str:
    box = ":box=1:boxcolor=black@0.55:boxborderw=18" if o.box else ":borderw=3:bordercolor=black"
    return (f"drawtext=fontfile={font}:textfile={textfile}:expansion=none"
            f":fontsize={o.size}:fontcolor=0x{o.color[1:]}{box}:line_spacing=10:text_align=C"
            f":x=(w-text_w)/2:y={_Y[o.position]}"
            f":enable='between(t,{o.start:g},{o.end:g})'")


def render(
    recipe: Recipe,
    out: str | Path,
    speech_wavs: list[Path],
    background_path: Path | None = None,
    font: Path = DEFAULT_FONT,
) -> str:
    """Render ``recipe`` to ``out``; returns the output's sha256."""
    if len(speech_wavs) != len(recipe.speech):
        raise ValueError(f"{recipe.case_id}: {len(recipe.speech)} speech lines in the recipe "
                         f"but {len(speech_wavs)} speech files given")
    if recipe.background.source is not None and background_path is None:
        raise ValueError(f"{recipe.case_id}: background source needs a background_path")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    dur = f"{recipe.duration:g}"

    with tempfile.TemporaryDirectory(prefix="evalsuite-render-") as tmp:
        tmp = Path(tmp)
        font_copy = tmp / "font.ttf"  # a path without spaces or quotes, safe in a filtergraph
        shutil.copyfile(font, font_copy)

        args: list[str] = []
        if recipe.background.color:
            args += ["-f", "lavfi", "-i",
                     f"color=c=0x{recipe.background.color[1:]}:s={WIDTH}x{HEIGHT}:r={FPS}"]
        else:
            args += ["-stream_loop", "-1", "-ss", f"{recipe.background.start:g}",
                     "-i", str(background_path)]
        args += ["-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=stereo"]
        for wav in speech_wavs:
            args += ["-i", str(wav)]

        chains = [f"[0:v]scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
                  f"crop={WIDTH}:{HEIGHT},setsar=1,fps={FPS},format=yuv420p[v0]"]
        last = "v0"
        for i, o in enumerate(recipe.overlays):
            tf = tmp / f"overlay{i}.txt"
            tf.write_text(_wrap(o), encoding="utf-8")
            chains.append(f"[{last}]{_drawtext(o, tf, font_copy)}[v{i + 1}]")
            last = f"v{i + 1}"

        mix = ["[1:a]"]
        if recipe.bg_audio_volume > 0 and recipe.background.source is not None:
            chains.append(f"[0:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
                          f"volume={recipe.bg_audio_volume:g}[bga]")
            mix.append("[bga]")
        for i, s in enumerate(recipe.speech):
            ms = int(round(s.start * 1000))
            chains.append(f"[{i + 2}:a]aresample={SAMPLE_RATE},aformat=channel_layouts=stereo,"
                          f"volume={s.volume:g},adelay={ms}:all=1[s{i}]")
            mix.append(f"[s{i}]")
        chains.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0[aout]")

        tmp_out = tmp / "out.mp4"
        args += [
            "-filter_complex", ";".join(chains),
            "-map", f"[{last}]", "-map", "[aout]", "-t", dur,
            "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-ar", str(SAMPLE_RATE),
            "-map_metadata", "-1", "-fflags", "+bitexact",
            "-flags:v", "+bitexact", "-flags:a", "+bitexact",
            "-movflags", "+faststart", str(tmp_out),
        ]
        run_ffmpeg(args)
        shutil.move(tmp_out, out)
    return sha256_file(out)
