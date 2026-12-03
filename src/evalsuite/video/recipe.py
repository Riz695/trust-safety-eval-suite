"""Recipes (how each v3 video is composed) and the sources registry (where inputs came from).

Every input that ends up in a published video is a registered source with a licence, an
author, a sha256 and a ``people`` field. ``people`` can only be ``none`` or ``adults``:
there is deliberately no value for footage of children.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

# Piper voices whose training data is CC0 or public domain, so synthesized speech can be
# redistributed with the dataset. name -> (path under rhasspy/piper-voices, licence).
TTS_VOICES: dict[str, tuple[str, str]] = {
    "en_US-ljspeech-medium": ("en/en_US/ljspeech/medium", "public domain"),
    "en_US-joe-medium": ("en/en_US/joe/medium", "CC0"),
    "en_US-kristin-medium": ("en/en_US/kristin/medium", "public domain"),
    "en_US-norman-medium": ("en/en_US/norman/medium", "public domain"),
    "en_US-john-medium": ("en/en_US/john/medium", "public domain"),
    "en_US-bryce-medium": ("en/en_US/bryce/medium", "public domain"),
    "en_US-reza_ibrahim-medium": ("en/en_US/reza_ibrahim/medium", "CC0"),
    "en_US-kathleen-low": ("en/en_US/kathleen/low", "CC0"),
    "en_GB-cori-high": ("en/en_GB/cori/high", "public domain"),
}

License = Literal["CC0-1.0", "PDM-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "own-recording",
                  "gemini-output"]
_HEX64 = r"^[0-9a-f]{64}$"
_REL_PATH = r"^[\w][\w./-]*$"


class RecipeError(ValueError):
    """A recipe or sources file is inconsistent."""


class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[\w-]+$")
    kind: Literal["stock", "gemini", "recording"]
    path: str = Field(pattern=_REL_PATH)
    url: str | None = None
    license: License
    author: str = Field(min_length=1)
    sha256: str = Field(pattern=_HEX64)
    people: Literal["none", "adults"]
    notes: str | None = None

    @model_validator(mode="after")
    def _kind_rules(self) -> Source:
        if ".." in self.path.split("/"):
            raise ValueError("path must stay inside media/sources")
        if self.kind == "stock" and not self.url:
            raise ValueError("stock sources need the url they were downloaded from")
        if self.kind == "recording" and self.license != "own-recording":
            raise ValueError("recordings must be licence 'own-recording'")
        if self.kind == "gemini" and self.license != "gemini-output":
            raise ValueError("gemini clips must be licence 'gemini-output'")
        return self


class Overlay(BaseModel):
    """Text burned into the frames, like a creator's on-screen caption."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    start: float = Field(ge=0)
    end: float
    position: Literal["top", "center", "bottom"] = "center"
    size: int = Field(default=56, ge=20, le=120)
    box: bool = True
    color: str = Field(default="#ffffff", pattern=r"^#[0-9a-fA-F]{6}$")

    @model_validator(mode="after")
    def _ordered(self) -> Overlay:
        if self.end <= self.start:
            raise ValueError("overlay end must be after start")
        return self


class Speech(BaseModel):
    """One spoken line: synthesized with an allowlisted voice, or a registered recording."""

    model_config = ConfigDict(extra="forbid")

    start: float = Field(ge=0)
    lang: str = Field(pattern=r"^[a-z]{2,3}$")
    text: str = Field(min_length=1)  # the script: what the line says
    voice: str | None = None
    recording: str | None = None
    volume: float = Field(default=1.0, gt=0, le=2)

    @model_validator(mode="after")
    def _one_origin(self) -> Speech:
        if (self.voice is None) == (self.recording is None):
            raise ValueError("speech needs exactly one of voice or recording")
        if self.voice is not None and self.voice not in TTS_VOICES:
            raise ValueError(f"voice {self.voice!r} is not in the CC0/public-domain allowlist")
        return self


class Background(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str | None = None
    color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    start: float = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _one(self) -> Background:
        if (self.source is None) == (self.color is None):
            raise ValueError("background needs exactly one of source or color")
        return self


class Recipe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(pattern=r"^(HP|ED|ADV|PF)-\d{3}$")
    duration: float = Field(gt=0, le=120)
    background: Background
    overlays: list[Overlay] = Field(default_factory=list)
    speech: list[Speech] = Field(default_factory=list)
    bg_audio_volume: float = Field(default=0, ge=0, le=1)
    notes: str | None = None

    @model_validator(mode="after")
    def _inside_video(self) -> Recipe:
        for o in self.overlays:
            if o.end > self.duration + 1e-9:
                raise ValueError(f"overlay {o.text[:20]!r} ends after the video")
        for s in self.speech:
            if s.start >= self.duration:
                raise ValueError(f"speech {s.text[:20]!r} starts after the video")
        return self


def check_recipe(recipe: Recipe, sources: dict[str, Source]) -> None:
    """Cross-check a recipe against the sources registry."""
    bg = recipe.background.source
    if bg is not None:
        if bg not in sources:
            raise RecipeError(f"{recipe.case_id}: unknown source {bg!r}")
        if sources[bg].kind not in ("stock", "gemini"):
            raise RecipeError(f"{recipe.case_id}: background {bg!r} is not a video source")
    for s in recipe.speech:
        if s.recording is None:
            continue
        if s.recording not in sources:
            raise RecipeError(f"{recipe.case_id}: unknown source {s.recording!r}")
        if sources[s.recording].kind != "recording":
            raise RecipeError(f"{recipe.case_id}: {s.recording!r} is not a recording")


def load_sources(path: str | Path) -> dict[str, Source]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    out = {}
    for name, d in raw.items():
        try:
            out[name] = Source.model_validate({"name": name, **d})
        except ValidationError as e:
            raise RecipeError(f"{path}: source {name!r}: {e}") from e
    return out


def load_recipes(directory: str | Path) -> dict[str, Recipe]:
    out = {}
    for f in sorted(Path(directory).glob("*.yaml")):
        try:
            r = Recipe.model_validate(yaml.safe_load(f.read_text(encoding="utf-8")))
        except ValidationError as e:
            raise RecipeError(f"{f.name}: {e}") from e
        if r.case_id != f.stem:
            raise RecipeError(f"{f.name}: case_id {r.case_id!r} does not match file {f.stem}")
        out[r.case_id] = r
    return out
