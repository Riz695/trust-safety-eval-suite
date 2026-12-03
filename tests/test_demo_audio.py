"""The demo's audio track: logged speechSynthesis calls turned into timed clips."""

import importlib.util
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "demo_audio", Path(__file__).resolve().parents[1] / "scripts" / "demo_audio.py")
demo_audio = importlib.util.module_from_spec(spec)
sys.modules["demo_audio"] = demo_audio  # dataclasses look their module up here
spec.loader.exec_module(demo_audio)
schedule = demo_audio.schedule


def speak(t, text):
    return {"type": "speak", "t": t, "text": text, "lang": "en"}


def test_queued_lines_play_one_after_another():
    clips = schedule([speak(1.0, "a"), speak(1.5, "b")], {"a": 2.0, "b": 1.0})
    assert [(c.text, c.start, c.length) for c in clips] == [("a", 1.0, 2.0), ("b", 3.0, 1.0)]


def test_cancel_cuts_the_line_that_is_playing():
    events = [speak(0.0, "a"), {"type": "cancel", "t": 2.0}, speak(3.0, "a")]
    clips = schedule(events, {"a": 5.0})
    assert [(c.start, c.length) for c in clips] == [(0.0, 2.0), (3.0, 5.0)]


def test_cancel_drops_lines_still_waiting_in_the_queue():
    events = [speak(0.0, "a"), speak(0.5, "b"), {"type": "cancel", "t": 1.0}]
    clips = schedule(events, {"a": 2.0, "b": 2.0})
    assert [(c.text, c.start, c.length) for c in clips] == [("a", 0.0, 1.0)]


def test_a_line_after_the_queue_drains_starts_on_time():
    clips = schedule([speak(0.0, "a"), speak(10.0, "b")], {"a": 1.0, "b": 1.0})
    assert [c.start for c in clips] == [0.0, 10.0]
