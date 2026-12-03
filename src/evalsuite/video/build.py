"""Build v3 videos: verify every source by sha256, synthesize speech, render, record hashes.

Layout (``media/`` is not in git; it is published to the Hugging Face dataset repo):

    media/sources/<source.path>      registered inputs: stock clips, Gemini clips, recordings
    media/v3/<case id>.mp4           rendered videos
    data/golden/v3/video_meta/manifest.jsonl
                                     sha256 + duration of every published video, plus the
                                     sha256 of the recipe it was built from (stale = rebuild)
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from .ffmpeg import probe, sha256_file
from .recipe import Recipe, RecipeError, Source, check_recipe
from .render import render


class ManifestEntry(BaseModel):
    id: str
    video: str
    sha256: str
    duration_s: float
    recipe_sha256: str


def verify_source(src: Source, sources_root: Path) -> Path:
    path = sources_root / src.path
    if not path.exists():
        raise RecipeError(f"source {src.name!r} missing: put it at {path}")
    got = sha256_file(path)
    if got != src.sha256:
        raise RecipeError(f"source {src.name!r} sha256 mismatch: registry {src.sha256[:12]}…, "
                          f"file {got[:12]}…")
    return path


def build_case(recipe: Recipe, recipe_file: Path, sources: dict[str, Source],
               media_root: Path, version: str = "v3",
               tts_cache: Path = Path(".cache/tts")) -> ManifestEntry:
    check_recipe(recipe, sources)
    src_root = media_root / "sources"
    bg = None
    if recipe.background.source:
        bg = verify_source(sources[recipe.background.source], src_root)
    wavs = []
    for s in recipe.speech:
        if s.recording:
            wavs.append(verify_source(sources[s.recording], src_root))
        else:
            from .tts import synthesize

            wavs.append(synthesize(s.text, s.voice, cache_dir=tts_cache))
    rel = f"{version}/{recipe.case_id}.mp4"
    out = media_root / rel
    digest = render(recipe, out, speech_wavs=wavs, background_path=bg)
    return ManifestEntry(id=recipe.case_id, video=rel, sha256=digest,
                         duration_s=round(probe(out).duration, 2),
                         recipe_sha256=sha256_file(recipe_file))


def read_manifest(path: Path) -> dict[str, ManifestEntry]:
    if not path.exists():
        return {}
    rows = [ManifestEntry.model_validate(json.loads(line))
            for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {r.id: r for r in rows}


def write_manifest(entries: dict[str, ManifestEntry], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(entries[k].model_dump_json() + "\n" for k in sorted(entries)),
                    encoding="utf-8")
