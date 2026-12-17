from __future__ import annotations

from pathlib import Path

import pytest

from killcut.demo import default_player, resolve_player
from killcut.errors import KillCutError
from killcut.models import DemoData, Kill, PlayerStat, RoundInfo


def demo() -> DemoData:
    players = [
        PlayerStat("Alpha", "111", kills=2, awp_kills=1),
        PlayerStat("Beta", "222", kills=2, awp_kills=2),
        PlayerStat("Gamma", "333", kills=1),
    ]
    kills = [
        Kill(100, 1, "Alpha", "111", "x", "awp"),
        Kill(200, 1, "Alpha", "111", "x", "ak47"),
        Kill(300, 1, "Beta", "222", "x", "awp"),
        Kill(400, 1, "Beta", "222", "x", "awp"),
        Kill(500, 1, "Gamma", "333", "x", "ak47"),
    ]
    return DemoData(
        path=Path("fake.dem"),
        map_name="de_dust2",
        server_name="",
        checksum="",
        players=players,
        kills=kills,
        rounds=[RoundInfo(1, 0, 1000)],
    )


def test_default_player_uses_top_fragger() -> None:
    assert default_player(demo()).name in {"Alpha", "Beta"}


def test_default_player_can_be_filtered_by_weapon() -> None:
    assert default_player(demo(), ["awp"]).name == "Beta"


def test_resolve_player_by_steamid_and_substring() -> None:
    data = demo()
    assert resolve_player(data, "111").name == "Alpha"
    assert resolve_player(data, "amm").name == "Gamma"
    assert resolve_player(data, "beta").name == "Beta"


def test_resolve_player_reports_unknown_and_ambiguous() -> None:
    with pytest.raises(KillCutError, match="not found"):
        resolve_player(demo(), "delta")
    with pytest.raises(KillCutError, match="ambiguous"):
        resolve_player(demo(), "a")
