from __future__ import annotations

import hashlib
import math
from bisect import bisect_right
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from .errors import KillCutError
from .models import DemoData, Kill, PlayerStat, RoundInfo, TICKRATE


def _text(value: Any) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    text = str(value).strip()
    if text.lower() == "nan":
        return ""
    return text


def _int(value: Any, default: int = 0) -> int:
    try:
        if pd.isna(value):
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def _flag(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes"}
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    return bool(value)


def _steamid(value: Any) -> str:
    text = _text(value)
    if text.endswith(".0") and text[:-2].isdigit():
        return text[:-2]
    return text


def _sha1(path: Path) -> str:
    digest = hashlib.sha1()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _records(frame: pd.DataFrame) -> Iterable[dict[str, Any]]:
    if frame is None or len(frame) == 0:
        return []
    return (row.to_dict() for _, row in frame.iterrows())


def _parse_rounds(parser: Any) -> list[RoundInfo]:
    starts = parser.parse_event("round_start")
    ends = parser.parse_event("round_end")
    start_by_round: dict[int, int] = {}
    for row in _records(starts):
        number = _int(row.get("round"), -1)
        tick = _int(row.get("tick"), -1)
        if number < 0 or tick < 0:
            continue
        if number not in start_by_round or tick < start_by_round[number]:
            start_by_round[number] = tick
    end_by_round: dict[int, int] = {}
    for row in _records(ends):
        number = _int(row.get("round"), -1)
        tick = _int(row.get("tick"), -1)
        if number < 0 or tick < 0:
            continue
        if number not in end_by_round or tick > end_by_round[number]:
            end_by_round[number] = tick
    if not start_by_round:
        raise KillCutError("No round_start events found in this demo.")
    rounds = [
        RoundInfo(number=number, start_tick=tick, end_tick=end_by_round.get(number))
        for number, tick in start_by_round.items()
    ]
    rounds.sort(key=lambda item: item.start_tick)
    return rounds


def parse_demo(path: str | Path, *, checksum: bool = True) -> DemoData:
    """Parse the parts of a CS2 demo that KillCut needs.

    The parser is imported lazily so importing the package (and running unit
    tests for pure highlight logic) does not require the compiled parser.
    """
    demo_path = Path(path).expanduser().resolve()
    if not demo_path.exists():
        raise KillCutError(f"Demo file not found: {demo_path}")
    if not demo_path.is_file():
        raise KillCutError(f"Not a file: {demo_path}")
    try:
        from demoparser2 import DemoParser
    except ImportError as exc:  # pragma: no cover - depends on environment
        raise KillCutError(
            "demoparser2 is not installed. Run: uv pip install -e ."
        ) from exc

    try:
        parser = DemoParser(str(demo_path))
        header = parser.parse_header() or {}
        rounds = _parse_rounds(parser)
        deaths = parser.parse_event("player_death")
    except KillCutError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise KillCutError(f"Could not parse demo {demo_path.name}: {exc}") from exc

    if deaths is None or len(deaths) == 0:
        raise KillCutError("No player_death events found in this demo.")

    starts = [item.start_tick for item in rounds]
    kills: list[Kill] = []
    for row in _records(deaths):
        tick = _int(row.get("tick"), -1)
        attacker = _text(row.get("attacker_name"))
        steamid = _steamid(row.get("attacker_steamid"))
        victim = _text(row.get("user_name")) or _text(row.get("victim_name"))
        if tick < 0 or not attacker or attacker.lower() == "world":
            continue
        index = bisect_right(starts, tick) - 1
        if index < 0:
            continue
        kills.append(
            Kill(
                tick=tick,
                round=rounds[index].number,
                attacker_name=attacker,
                attacker_steamid=steamid,
                victim_name=victim,
                weapon=_text(row.get("weapon")).lower() or "unknown",
                headshot=_flag(row.get("headshot")),
                penetrated=bool(_int(row.get("penetrated"), 0)),
                noscope=_flag(row.get("noscope")),
                attackerblind=_flag(row.get("attackerblind")),
                attackerinair=_flag(row.get("attackerinair")),
            )
        )
    kills.sort(key=lambda item: item.tick)

    players: dict[str, PlayerStat] = {}
    for kill in kills:
        key = kill.attacker_steamid or kill.attacker_name
        player = players.get(key)
        if player is None:
            player = PlayerStat(
                name=kill.attacker_name,
                steamid=kill.attacker_steamid,
            )
            players[key] = player
        player.kills += 1
        if kill.weapon == "awp":
            player.awp_kills += 1
        if kill.headshot:
            player.headshot_kills += 1

    ordered_players = sorted(players.values(), key=lambda item: (-item.kills, item.name.lower()))
    return DemoData(
        path=demo_path,
        map_name=_text(header.get("map_name")),
        server_name=_text(header.get("server_name")),
        checksum=_sha1(demo_path) if checksum else "",
        players=ordered_players,
        kills=kills,
        rounds=rounds,
        patch_version=_text(header.get("patch_version")),
        tickrate=TICKRATE,
    )


def resolve_player(data: DemoData, spec: str) -> PlayerStat:
    """Resolve a player by SteamID, exact name, or unique case-insensitive name."""
    needle = spec.strip()
    if not needle:
        raise KillCutError("Player name/SteamID is empty.")

    for player in data.players:
        if player.steamid == needle:
            return player

    lowered = needle.casefold()
    exact = [
        player
        for player in data.players
        if player.name.casefold() == lowered or player.steamid.casefold() == lowered
    ]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        names = ", ".join(f"{item.name} ({item.steamid})" for item in exact)
        raise KillCutError(f"Player {spec!r} is ambiguous: {names}")

    partial = [
        player
        for player in data.players
        if lowered in player.name.casefold() or lowered in player.steamid
    ]
    if len(partial) == 1:
        return partial[0]
    if partial:
        names = ", ".join(f"{item.name} ({item.steamid})" for item in partial)
        raise KillCutError(f"Player {spec!r} is ambiguous: {names}")

    available = ", ".join(f"{item.name} ({item.steamid})" for item in data.players)
    raise KillCutError(
        f"Player {spec!r} was not found. Players with kills: {available or 'none'}"
    )


def default_player(
    data: DemoData,
    weapons: Iterable[str] | None = None,
) -> PlayerStat:
    """Pick the top fragger, optionally restricted to the requested weapons."""
    wanted = {weapon.lower() for weapon in weapons or ()}
    if not wanted:
        if not data.players:
            raise KillCutError("This demo contains no player kills.")
        return max(data.players, key=lambda item: (item.kills, item.name))
    counts: dict[str, int] = {}
    for kill in data.kills:
        if kill.weapon in wanted:
            key = kill.attacker_steamid or kill.attacker_name
            counts[key] = counts.get(key, 0) + 1
    if not counts:
        raise KillCutError(f"No kills with weapon filter: {', '.join(sorted(wanted))}")
    key = max(counts, key=lambda item: counts[item])
    for player in data.players:
        if (player.steamid or player.name) == key:
            return player
    raise KillCutError("Could not resolve the default player.")
