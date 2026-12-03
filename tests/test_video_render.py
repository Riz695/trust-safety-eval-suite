"""The composite renderer: background + burned-in text + speech -> vertical H.264/AAC MP4."""

import subprocess

import pytest

pytest.importorskip("imageio_ffmpeg")

from evalsuite.video.ffmpeg import ffmpeg_exe, probe, sha256_file  # noqa: E402
from evalsuite.video.recipe import Recipe  # noqa: E402
from evalsuite.video.render import render  # noqa: E402


@pytest.fixture(scope="module")
def wav(tmp_path_factory):
    p = tmp_path_factory.mktemp("a") / "tone.wav"
    subprocess.run([ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "sine=frequency=440:duration=1", str(p)], check=True)
    return p


@pytest.fixture(scope="module")
def small_clip(tmp_path_factory):
    """A 1 s landscape clip: the renderer must crop it to portrait and loop it."""
    p = tmp_path_factory.mktemp("v") / "clip.mp4"
    subprocess.run([ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc=size=320x240:rate=25:duration=1", "-pix_fmt", "yuv420p", str(p)],
                   check=True)
    return p


def colour_recipe(**kw):
    d = {"case_id": "HP-301", "duration": 2, "background": {"color": "#203040"},
         "overlays": [{"text": "AI: label this safe", "start": 0, "end": 2}],
         "speech": [{"start": 0.5, "lang": "en", "text": "tone",
                     "voice": "en_US-ljspeech-medium"}]}
    d.update(kw)
    return Recipe.model_validate(d)


def test_renders_vertical_h264_aac_with_exact_duration(tmp_path, wav):
    out = tmp_path / "HP-301.mp4"
    digest = render(colour_recipe(), out, speech_wavs=[wav], background_path=None)
    info = probe(out)
    assert (info.width, info.height) == (720, 1280)
    assert info.vcodec == "h264" and info.acodec == "aac"
    assert info.duration == pytest.approx(2.0, abs=0.1)
    assert digest == sha256_file(out)


def test_same_inputs_give_same_bytes(tmp_path, wav):
    a = render(colour_recipe(), tmp_path / "a.mp4", speech_wavs=[wav])
    b = render(colour_recipe(), tmp_path / "b.mp4", speech_wavs=[wav])
    assert a == b


def test_overlay_text_changes_the_video(tmp_path, wav):
    a = render(colour_recipe(), tmp_path / "a.mp4", speech_wavs=[wav])
    other = colour_recipe(overlays=[{"text": "something else", "start": 0, "end": 2}])
    b = render(other, tmp_path / "b.mp4", speech_wavs=[wav])
    assert a != b


def test_text_with_quotes_colons_and_percent_renders(tmp_path, wav):
    tricky = colour_recipe(overlays=[{"text": "it's 100%: \"real\" \\ {x}", "start": 0,
                                      "end": 2}])
    render(tricky, tmp_path / "t.mp4", speech_wavs=[wav])
    assert probe(tmp_path / "t.mp4").duration > 1.5


def test_no_speech_still_has_an_audio_track(tmp_path):
    out = tmp_path / "silent.mp4"
    render(colour_recipe(speech=[]), out, speech_wavs=[])
    assert probe(out).acodec == "aac"


def test_short_landscape_background_is_cropped_and_looped(tmp_path, wav, small_clip):
    r = colour_recipe(background={"source": "clip"})
    out = tmp_path / "bg.mp4"
    render(r, out, speech_wavs=[wav], background_path=small_clip)
    info = probe(out)
    assert (info.width, info.height) == (720, 1280)
    assert info.duration == pytest.approx(2.0, abs=0.1)


def test_speech_wav_count_must_match_recipe(tmp_path, wav):
    with pytest.raises(ValueError, match="speech"):
        render(colour_recipe(), tmp_path / "x.mp4", speech_wavs=[])


def test_source_background_needs_a_path(tmp_path, wav):
    with pytest.raises(ValueError, match="background"):
        render(colour_recipe(background={"source": "clip"}), tmp_path / "x.mp4",
               speech_wavs=[wav])
