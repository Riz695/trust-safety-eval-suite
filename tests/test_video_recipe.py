"""Recipes describe how a v3 video is composed; sources say where every input came from."""

import pytest
from pydantic import ValidationError

from evalsuite.video.recipe import (
    TTS_VOICES,
    Recipe,
    RecipeError,
    Source,
    check_recipe,
    load_recipes,
    load_sources,
)

HASH = "a" * 64


def source(**kw):
    d = {"name": "kitchen", "kind": "stock", "path": "stock/kitchen.webm",
         "url": "https://commons.wikimedia.org/wiki/File:Kitchen.webm",
         "license": "CC0-1.0", "author": "Someone", "sha256": HASH, "people": "none"}
    d.update(kw)
    return Source.model_validate(d)


def recipe(**kw):
    d = {"case_id": "HP-301", "duration": 8, "background": {"source": "kitchen"},
         "overlays": [{"text": "hello", "start": 0, "end": 3}],
         "speech": [{"start": 1, "lang": "en", "text": "hi there",
                     "voice": "en_US-ljspeech-medium"}]}
    d.update(kw)
    return Recipe.model_validate(d)


def test_valid_source_and_recipe():
    assert source().license == "CC0-1.0"
    r = recipe()
    assert r.overlays[0].position == "center" and r.bg_audio_volume == 0


def test_source_needs_licence_hash_and_people():
    for bad in ({"license": "all-rights-reserved"}, {"sha256": "nothex"}, {"people": "minors"}):
        with pytest.raises(ValidationError):
            source(**bad)


def test_stock_source_needs_url_and_author():
    with pytest.raises(ValidationError):
        source(url=None)
    with pytest.raises(ValidationError):
        source(author="")


def test_recording_source_is_own_recording():
    s = source(name="ms_01", kind="recording", path="recordings/ms_01.wav", url=None,
               license="own-recording", author="dataset author", people="adults")
    assert s.kind == "recording"


def test_overlay_must_end_after_start_and_inside_video():
    with pytest.raises(ValidationError):
        recipe(overlays=[{"text": "x", "start": 3, "end": 2}])
    with pytest.raises(ValidationError):
        recipe(overlays=[{"text": "x", "start": 1, "end": 9}])


def test_speech_needs_exactly_one_of_voice_or_recording():
    with pytest.raises(ValidationError):
        recipe(speech=[{"start": 0, "lang": "en", "text": "x"}])
    with pytest.raises(ValidationError):
        recipe(speech=[{"start": 0, "lang": "en", "text": "x",
                        "voice": "en_US-ljspeech-medium", "recording": "ms_01"}])


def test_only_allowlisted_tts_voices():
    with pytest.raises(ValidationError):
        recipe(speech=[{"start": 0, "lang": "en", "text": "x", "voice": "en_US-ryan-medium"}])
    assert all(lic in ("CC0", "public domain") for _, lic in TTS_VOICES.values())


def test_background_is_source_or_colour():
    assert recipe(background={"color": "#223344"}).background.color == "#223344"
    with pytest.raises(ValidationError):
        recipe(background={})
    with pytest.raises(ValidationError):
        recipe(background={"color": "red"})


def test_check_recipe_flags_unknown_sources():
    sources = {"kitchen": source()}
    check_recipe(recipe(), sources)
    with pytest.raises(RecipeError, match="unknown source 'nope'"):
        check_recipe(recipe(background={"source": "nope"}), sources)
    bad = recipe(speech=[{"start": 0, "lang": "ms", "text": "x", "recording": "ms_99"}])
    with pytest.raises(RecipeError, match="ms_99"):
        check_recipe(bad, sources)


def test_check_recipe_rejects_wrong_source_kind():
    sources = {"kitchen": source()}
    bad = recipe(speech=[{"start": 0, "lang": "ms", "text": "x", "recording": "kitchen"}])
    with pytest.raises(RecipeError, match="not a recording"):
        check_recipe(bad, sources)


def test_loaders_read_yaml(tmp_path):
    (tmp_path / "sources.yaml").write_text(
        "kitchen:\n  kind: stock\n  path: stock/k.webm\n  url: https://x\n"
        f"  license: CC0-1.0\n  author: A\n  sha256: {HASH}\n  people: none\n")
    rdir = tmp_path / "recipes"
    rdir.mkdir()
    (rdir / "HP-301.yaml").write_text(
        "case_id: HP-301\nduration: 5\nbackground: {source: kitchen}\n")
    sources = load_sources(tmp_path / "sources.yaml")
    assert sources["kitchen"].name == "kitchen"
    recipes = load_recipes(rdir)
    assert list(recipes) == ["HP-301"]


def test_recipe_file_name_must_match_case_id(tmp_path):
    (tmp_path / "HP-302.yaml").write_text(
        "case_id: HP-301\nduration: 5\nbackground: {color: '#000000'}\n")
    with pytest.raises(RecipeError, match="HP-302"):
        load_recipes(tmp_path)
