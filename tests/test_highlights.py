from __future__ import annotations

import pytest

from killcut.highlights import build_highlights, select_highlights, weapon_label
from killcut.models import Kill, RoundInfo


def kill(
    tick: int,
    *,
    round_number: int = 1,
    weapon: str = "awp",
    headshot: bool = False,
    penetrated: bool = False,
    noscope: bool = False,
    attackerblind: bool = False,
    attackerinair: bool = False,
) -> Kill:
    return Kill(
        tick=tick,
        round=round_number,
        attacker_name="Tester",
        attacker_steamid="76561190000000000",
        victim_name="Victim",
        weapon=weapon,
        headshot=headshot,
        penetrated=penetrated,
        noscope=noscope,
        attackerblind=attackerblind,
        attackerinair=attackerinair,
    )


def test_empty_input_returns_no_highlights() -> None:
    assert build_highlights([], [RoundInfo(1, 0, 1000)]) == []


def test_kills_close_together_are_merged() -> None:
    rounds = [RoundInfo(1, 0, 2000), RoundInfo(2, 3000, 5000)]
    highlights = build_highlights(
        [kill(640), kill(640 + 7 * 64)],
        rounds,
        chain_gap=8,
        pre=4,
        post=2,
    )
    assert len(highlights) == 1
    highlight = highlights[0]
    assert highlight.kill_count == 2
    assert highlight.start_tick == 640 - 4 * 64
    assert highlight.end_tick == 1088 + 2 * 64
    assert highlight.label == "DOUBLE KILL"


def test_kills_farther_than_chain_gap_are_separate() -> None:
    highlights = build_highlights(
        [kill(640), kill(640 + 9 * 64)],
        [RoundInfo(1, 0, 3000)],
        chain_gap=8,
    )
    assert len(highlights) == 2
    assert [item.kill_count for item in highlights] == [1, 1]


def test_clip_start_is_clamped_to_round_start() -> None:
    highlights = build_highlights(
        [kill(720)],
        [RoundInfo(1, 700, 2000)],
        pre=4,
    )
    assert highlights[0].start_tick == 700


def test_clip_end_does_not_spill_into_next_round() -> None:
    highlights = build_highlights(
        [kill(3000)],
        [RoundInfo(1, 0, 3010), RoundInfo(2, 3050, 4000)],
        post=2,
    )
    assert highlights[0].end_tick == 3049


def test_weapon_filter_and_min_kills() -> None:
    kills = [
        kill(100, weapon="awp"),
        kill(200, weapon="ak47"),
        kill(300, weapon="awp"),
    ]
    highlights = build_highlights(
        kills,
        [RoundInfo(1, 0, 2000)],
        weapons=("awp",),
        chain_gap=4,
        min_kills=2,
    )
    assert len(highlights) == 1
    assert [item.weapon for item in highlights[0].kills] == ["awp", "awp"]


def test_tags_label_and_score() -> None:
    highlights = build_highlights(
        [
            kill(100, headshot=True),
            kill(200, noscope=True, penetrated=True),
        ],
        [RoundInfo(1, 0, 2000)],
        chain_gap=8,
    )
    highlight = highlights[0]
    assert highlight.label == "DOUBLE KILL"
    assert set(highlight.tags) == {"HEADSHOT", "NO-SCOPE", "WALLBANG"}
    assert highlight.score == 2 * 100 + 80 + 2 * 10 + 15 + 50 + 30
    assert highlight.weapons == ["awp"]
    assert highlight.duration_seconds == pytest.approx((200 + 2 * 64) / 64)


def test_select_highlights_keeps_best_and_restores_chronology() -> None:
    rounds = [RoundInfo(1, 0, 10000)]
    first = build_highlights([kill(100)], rounds)[0]
    double = build_highlights([kill(500), kill(600)], rounds)[0]
    last = build_highlights([kill(900, noscope=True)], rounds)[0]
    selected = select_highlights([first, double, last], top=2)
    assert [item.kill_count for item in selected] == [2, 1]
    assert [item.kills[0].tick for item in selected] == [500, 900]
    assert select_highlights([first, double, last], top=0) == [first, double, last]


def test_weapon_labels() -> None:
    assert weapon_label("awp") == "AWP"
    assert weapon_label("m4a1_silencer") == "M4A1-S"
    assert weapon_label("some_new_gun") == "SOME NEW GUN"
