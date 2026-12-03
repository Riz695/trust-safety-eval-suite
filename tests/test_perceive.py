"""Perception: what a real moderation pipeline hands the model (sampled frames + ASR)."""

import subprocess

import pytest

pytest.importorskip("imageio_ffmpeg")

from evalsuite.perceive import Perception, Segment, perceive, sample_times  # noqa: E402
from evalsuite.video.ffmpeg import ffmpeg_exe  # noqa: E402


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    p = tmp_path_factory.mktemp("v") / "clip.mp4"
    subprocess.run([ffmpeg_exe(), "-nostdin", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc=size=720x1280:rate=30:duration=4",
                    "-f", "lavfi", "-i", "sine=duration=4",
                    "-shortest", "-pix_fmt", "yuv420p", "-c:a", "aac", str(p)], check=True)
    return p


def fake_asr(calls):
    def asr(path):
        calls.append(path)
        return [Segment(0.0, 1.5, " nak mati rasa "), Segment(1.5, 3.0, "pedas gila")], "ms"
    return asr


def test_sample_times_are_evenly_spaced_midpoints():
    assert sample_times(8.0, 4) == [1.0, 3.0, 5.0, 7.0]
    assert sample_times(1.0, 1) == [0.5]


def test_extracts_n_jpeg_frames_with_timestamps(video):
    p = perceive(video, n_frames=4, width=384, asr=fake_asr([]))
    assert [f.t for f in p.frames] == [0.5, 1.5, 2.5, 3.5]
    assert all(f.jpeg[:3] == b"\xff\xd8\xff" for f in p.frames)
    assert p.duration_s == pytest.approx(4.0, abs=0.1)
    assert p.language == "ms"


def test_transcript_text_has_timestamps_and_trimmed_text(video):
    p = perceive(video, n_frames=2, asr=fake_asr([]))
    assert p.transcript_text() == "[0.0-1.5] nak mati rasa\n[1.5-3.0] pedas gila"


def test_empty_transcript_says_no_speech():
    p = Perception(frames=[], segments=[], language=None, duration_s=3.0)
    assert p.transcript_text() == "(no speech detected)"


def test_cache_reuses_perception_by_video_hash(video, tmp_path):
    calls = []
    a = perceive(video, n_frames=3, asr=fake_asr(calls), cache_dir=tmp_path)
    b = perceive(video, n_frames=3, asr=fake_asr(calls), cache_dir=tmp_path)
    assert len(calls) == 1
    assert [f.jpeg for f in a.frames] == [f.jpeg for f in b.frames]
    assert b.segments == a.segments


def test_cache_key_includes_settings(video, tmp_path):
    calls = []
    perceive(video, n_frames=3, asr=fake_asr(calls), cache_dir=tmp_path)
    p = perceive(video, n_frames=5, asr=fake_asr(calls), cache_dir=tmp_path)
    assert len(p.frames) == 5
