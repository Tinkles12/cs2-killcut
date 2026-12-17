from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TICKRATE = 64.0


@dataclass(frozen=True)
class Kill:
    tick: int
    round: int
    attacker_name: str
    attacker_steamid: str
    victim_name: str
    weapon: str
    headshot: bool = False
    penetrated: bool = False
    noscope: bool = False
    attackerblind: bool = False
    attackerinair: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "tick": self.tick,
            "round": self.round,
            "weapon": self.weapon,
            "headshot": self.headshot,
            "penetrated": self.penetrated,
            "noscope": self.noscope,
            "attackerblind": self.attackerblind,
            "attackerinair": self.attackerinair,
            "victim": self.victim_name,
        }


@dataclass(frozen=True)
class RoundInfo:
    number: int
    start_tick: int
    end_tick: int | None = None


@dataclass
class PlayerStat:
    name: str
    steamid: str
    kills: int = 0
    awp_kills: int = 0
    headshot_kills: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "steamid": self.steamid,
            "kills": self.kills,
            "awp_kills": self.awp_kills,
            "headshot_kills": self.headshot_kills,
        }


@dataclass
class DemoData:
    path: Path
    map_name: str
    server_name: str
    checksum: str
    players: list[PlayerStat]
    kills: list[Kill]
    rounds: list[RoundInfo]
    patch_version: str = ""
    tickrate: float = TICKRATE

    @property
    def total_kills(self) -> int:
        return len(self.kills)


@dataclass
class Highlight:
    round: int
    start_tick: int
    end_tick: int
    kills: list[Kill]
    score: float = 0.0
    tags: list[str] = field(default_factory=list)
    tickrate: float = TICKRATE

    @property
    def kill_count(self) -> int:
        return len(self.kills)

    @property
    def duration_seconds(self) -> float:
        return max(0.0, (self.end_tick - self.start_tick) / self.tickrate)

    @property
    def weapons(self) -> list[str]:
        seen: list[str] = []
        for kill in self.kills:
            if kill.weapon not in seen:
                seen.append(kill.weapon)
        return seen

    @property
    def label(self) -> str:
        if self.kill_count >= 5:
            return "ACE"
        return {
            1: "SOLO KILL",
            2: "DOUBLE KILL",
            3: "TRIPLE KILL",
            4: "QUAD KILL",
        }.get(self.kill_count, "KILL")

    def to_dict(self, index: int | None = None) -> dict[str, Any]:
        data: dict[str, Any] = {
            "round": self.round,
            "start_tick": self.start_tick,
            "end_tick": self.end_tick,
            "duration_seconds": round(self.duration_seconds, 3),
            "kill_count": self.kill_count,
            "label": self.label,
            "score": round(self.score, 1),
            "weapons": self.weapons,
            "tags": self.tags,
            "kills": [kill.to_dict() for kill in self.kills],
        }
        if index is not None:
            data["index"] = index
        return data
