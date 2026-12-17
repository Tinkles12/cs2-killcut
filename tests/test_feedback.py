from __future__ import annotations

import array
import wave
from pathlib import Path

from killcut.feedback import (
    KillCue,
    build_kill_cues,
    schedule_banners,
    write_kill_sound,
)


def test_build_kill_cues_uses_tick_offsets_and_kill_details() -> None:
    item = {
        "kills": [
            {
                "tick": 1096,
                "victim": "Second",
                "weapon": "awp",
                "headshot": True,
                "penetrated": True,
            },
            {
                "tick": 744,
                "victim": "First",
                "weapon": "usp_silencer",
                "headshot": False,
            },
        ]
    }
    cues = build_kill_cues(
        item,
        744,
        tickrate=64.0,
        speed=1.0,
        duration=10.0,
    )
    assert [cue.time for cue in cues] == [0.0, 5.5]
    assert [cue.index for cue in cues] == [1, 2]
    assert [cue.total for cue in cues] == [2, 2]
    assert cues[0].victim == "First"
    assert cues[0].weapon == "USP-S"
    assert cues[1].headshot is True
    assert cues[1].tags == ("HEADSHOT", "WALLBANG")


def test_schedule_banners_does_not_overlap() -> None:
    cues = [KillCue(1.0), KillCue(1.15), KillCue(5.0)]
    windows = schedule_banners(cues, duration=10.0)
    assert windows[0] is None
    first, second = windows[1], windows[2]
    assert first is not None and second is not None
    assert first[1] < 5.0
    assert second[0] >= 4.9


def test_write_kill_sound_produces_a_short_stereo_track(tmp_path: Path) -> None:
    destination = write_kill_sound(
        tmp_path / "kill.wav",
        [KillCue(0.5), KillCue(0.8, headshot=True)],
        duration=1.2,
    )
    with wave.open(str(destination), "rb") as handle:
        assert handle.getnchannels() == 2
        assert handle.getsampwidth() == 2
        assert handle.getframerate() == 48_000
        assert handle.getnframes() == int(1.2 * 48_000)
        raw = array.array("h")
        raw.frombytes(handle.readframes(handle.getnframes()))
    left = raw[0::2]
    assert max(abs(value) for value in left[:4800]) == 0
    assert max(abs(value) for value in left[24_000:33_600]) > 1000
