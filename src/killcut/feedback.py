from __future__ import annotations

import array
import math
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from .highlights import weapon_label

SAMPLE_RATE = 48_000
SFX_DURATION = 0.24


@dataclass(frozen=True)
class KillCue:
    time: float
    headshot: bool = False
    victim: str = ""
    weapon: str = ""
    tags: tuple[str, ...] = ()
    index: int = 1
    total: int = 1


def _kill_tags(kill: dict[str, Any]) -> tuple[str, ...]:
    tags: list[str] = []
    if kill.get("headshot"):
        tags.append("HEADSHOT")
    if kill.get("noscope"):
        tags.append("NO-SCOPE")
    if kill.get("penetrated"):
        tags.append("WALLBANG")
    if kill.get("attackerblind"):
        tags.append("BLIND")
    if kill.get("attackerinair"):
        tags.append("AIRBORNE")
    return tuple(tags)


def build_kill_cues(
    item: dict[str, Any],
    start_tick: int,
    *,
    tickrate: float,
    speed: float,
    duration: float | None = None,
) -> list[KillCue]:
    """Convert kill ticks in a plan item to clip-relative seconds."""
    if tickrate <= 0 or speed <= 0:
        return []
    raw: list[tuple[float, dict[str, Any]]] = []
    for kill in item.get("kills", []):
        if "tick" not in kill:
            continue
        relative = (int(kill["tick"]) - start_tick) / tickrate / speed
        if relative < -0.1:
            continue
        if duration is not None and relative > duration + 0.05:
            continue
        raw.append((max(0.0, relative), kill))
    raw.sort(key=lambda pair: pair[0])
    cues: list[KillCue] = []
    total = len(raw)
    for number, (relative, kill) in enumerate(raw, start=1):
        cues.append(
            KillCue(
                time=relative,
                headshot=bool(kill.get("headshot")),
                victim=str(kill.get("victim") or "ENEMY"),
                weapon=weapon_label(str(kill.get("weapon") or "kill")),
                tags=_kill_tags(kill),
                index=number,
                total=total,
            )
        )
    return cues


def schedule_banners(
    cues: Sequence[KillCue],
    duration: float,
) -> list[tuple[float, float] | None]:
    """Give each kill a banner window without overlapping the next one."""
    windows: list[tuple[float, float] | None] = []
    for number, cue in enumerate(cues):
        start = max(0.04, cue.time - 0.04)
        end = min(cue.time + 0.92, max(0.1, duration - 0.08))
        if number + 1 < len(cues):
            end = min(end, cues[number + 1].time - 0.04)
        if end - start < 0.24:
            windows.append(None)
        else:
            windows.append((start, end))
    return windows


def write_kill_sound(
    path: str | Path,
    cues: Sequence[KillCue],
    duration: float,
    *,
    sample_rate: int = SAMPLE_RATE,
) -> Path:
    """Write a small synthesized kill-confirmation track for one clip."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    frames = max(1, int(round(duration * sample_rate)))
    left = [0.0] * frames
    right = [0.0] * frames
    cue_frames = max(1, int(round(SFX_DURATION * sample_rate)))
    for cue in cues:
        if cue.time < 0 or cue.time >= duration:
            continue
        start = int(round(cue.time * sample_rate))
        count = min(cue_frames, frames - start)
        if count <= 0:
            continue
        f1, f2 = (2093.0, 3136.0) if cue.headshot else (1568.0, 2349.0)
        tau = 2.0 * math.pi
        for offset in range(count):
            t = offset / sample_rate
            attack = min(1.0, t / 0.004)
            envelope = attack * math.exp(-t / 0.055)
            value = (
                0.32
                * envelope
                * (0.62 * math.sin(tau * f1 * t) + 0.38 * math.sin(tau * f2 * t))
            )
            left[start + offset] += value
            right[start + offset] += value * 0.9
    samples = array.array("h")
    for left_value, right_value in zip(left, right):
        for channel in (left_value, right_value):
            clipped = max(-1.0, min(1.0, channel))
            samples.append(int(round(clipped * 32767.0)))
    with wave.open(str(destination), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(samples.tobytes())
    return destination
