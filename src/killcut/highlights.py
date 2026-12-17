from __future__ import annotations

from collections import defaultdict
from typing import Iterable, Sequence

from .models import Highlight, Kill, RoundInfo, TICKRATE

WEAPON_LABELS = {
    "ak47": "AK-47",
    "awp": "AWP",
    "bizon": "PP-Bizon",
    "deagle": "Desert Eagle",
    "famas": "FAMAS",
    "fiveseven": "Five-SeveN",
    "g3sg1": "G3SG1",
    "galilar": "Galil AR",
    "glock": "Glock-18",
    "hegrenade": "HE Grenade",
    "incgrenade": "Incendiary",
    "knife": "Knife",
    "m4a1": "M4A1",
    "m4a1_silencer": "M4A1-S",
    "mac10": "MAC-10",
    "mag7": "MAG-7",
    "molotov": "Molotov",
    "mp7": "MP7",
    "mp9": "MP9",
    "negev": "Negev",
    "nova": "Nova",
    "p2000": "P2000",
    "p250": "P250",
    "p90": "P90",
    "sawedoff": "Sawed-Off",
    "scar20": "SCAR-20",
    "sg556": "SG 553",
    "smokegrenade": "Smoke Grenade",
    "ssg08": "SSG 08",
    "tec9": "Tec-9",
    "ump45": "UMP-45",
    "usp_silencer": "USP-S",
    "xm1014": "XM1014",
}


def weapon_label(name: str) -> str:
    normalized = name.strip().lower()
    if normalized in WEAPON_LABELS:
        return WEAPON_LABELS[normalized]
    return normalized.replace("_", " ").upper()


def _tags(kills: Sequence[Kill]) -> list[str]:
    tags: list[str] = []
    checks = [
        ("HEADSHOT", any(kill.headshot for kill in kills)),
        ("NO-SCOPE", any(kill.noscope for kill in kills)),
        ("WALLBANG", any(kill.penetrated for kill in kills)),
        ("BLIND", any(kill.attackerblind for kill in kills)),
        ("AIRBORNE", any(kill.attackerinair for kill in kills)),
    ]
    for tag, enabled in checks:
        if enabled:
            tags.append(tag)
    return tags


def _score(kills: Sequence[Kill]) -> float:
    score = len(kills) * 100.0
    score += max(0, len(kills) - 1) * 80.0
    for kill in kills:
        if kill.weapon == "awp":
            score += 10
        if kill.headshot:
            score += 15
        if kill.noscope:
            score += 50
        if kill.penetrated:
            score += 30
        if kill.attackerblind:
            score += 40
        if kill.attackerinair:
            score += 20
    return score


def build_highlights(
    kills: Sequence[Kill],
    rounds: Sequence[RoundInfo],
    *,
    chain_gap: float = 8.0,
    pre: float = 4.0,
    post: float = 2.0,
    min_kills: int = 1,
    weapons: Iterable[str] | None = None,
    tickrate: float = TICKRATE,
) -> list[Highlight]:
    """Group a player's kills into clip candidates.

    Kills in the same round are merged when the gap between consecutive kills
    is at most ``chain_gap`` seconds. Clip bounds are tick-based, clamped to the
    round start, and allowed to show a short round-end aftermath.
    """
    if not kills:
        return []
    wanted = {weapon.lower() for weapon in weapons or ()}
    rounds_by_number = {item.number: item for item in rounds}
    gap_ticks = chain_gap * tickrate
    pre_ticks = pre * tickrate
    post_ticks = post * tickrate
    by_round: dict[int, list[Kill]] = defaultdict(list)
    for kill in kills:
        if wanted and kill.weapon.lower() not in wanted:
            continue
        by_round[kill.round].append(kill)

    ordered_rounds = sorted(rounds_by_number.values(), key=lambda item: item.start_tick)
    next_start: dict[int, int | None] = {}
    for index, round_info in enumerate(ordered_rounds):
        next_start[round_info.number] = (
            ordered_rounds[index + 1].start_tick
            if index + 1 < len(ordered_rounds)
            else None
        )

    highlights: list[Highlight] = []
    for round_info in ordered_rounds:
        round_kills = sorted(by_round.get(round_info.number, []), key=lambda item: item.tick)
        if not round_kills:
            continue
        chains: list[list[Kill]] = []
        current: list[Kill] = []
        for kill in round_kills:
            if current and kill.tick - current[-1].tick > gap_ticks:
                chains.append(current)
                current = []
            current.append(kill)
        if current:
            chains.append(current)

        for chain in chains:
            if len(chain) < min_kills:
                continue
            start = max(round_info.start_tick, chain[0].tick - int(pre_ticks))
            end = chain[-1].tick + int(post_ticks)
            following = next_start.get(round_info.number)
            if following is not None:
                end = min(end, following - 1)
            if end <= start:
                end = start + max(1, int(post_ticks))
            highlights.append(
                Highlight(
                    round=round_info.number,
                    start_tick=start,
                    end_tick=end,
                    kills=list(chain),
                    score=_score(chain),
                    tags=_tags(chain),
                    tickrate=tickrate,
                )
            )
    highlights.sort(key=lambda item: (item.start_tick, item.end_tick))
    return highlights


def select_highlights(highlights: Sequence[Highlight], top: int = 12) -> list[Highlight]:
    """Pick the highest-scoring clips while preserving chronological order."""
    if top <= 0:
        return sorted(highlights, key=lambda item: (item.start_tick, item.end_tick))
    ranked = sorted(
        highlights,
        key=lambda item: (-item.score, -item.kill_count, item.start_tick),
    )
    chosen = ranked[:top]
    return sorted(chosen, key=lambda item: (item.start_tick, item.end_tick))
