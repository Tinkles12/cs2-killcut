from __future__ import annotations

from pathlib import Path

from killcut.models import DemoData, Highlight, Kill, PlayerStat, RoundInfo
from killcut.planning import HighlightOptions, build_compilation, build_plan, parse_steamid


def sample_demo() -> DemoData:
    return DemoData(
        path=Path("C:/demos/sample.dem"),
        map_name="de_dust2",
        server_name="Test server",
        checksum="abc123",
        players=[
            PlayerStat("Tinkles", "76561198987445148", kills=2, awp_kills=2),
            PlayerStat("Other", "76561190000000001", kills=1),
        ],
        kills=[
            Kill(100, 1, "Tinkles", "76561198987445148", "A", "awp"),
            Kill(200, 1, "Tinkles", "76561198987445148", "B", "awp"),
        ],
        rounds=[RoundInfo(1, 0, 500)],
    )


def sample_highlight() -> Highlight:
    return Highlight(
        round=1,
        start_tick=0,
        end_tick=328,
        kills=[
            Kill(100, 1, "Tinkles", "76561198987445148", "A", "awp"),
            Kill(200, 1, "Tinkles", "76561198987445148", "B", "awp"),
        ],
        score=390,
        tags=["HEADSHOT"],
    )


def test_build_plan_contains_metadata_and_totals() -> None:
    demo = sample_demo()
    target = demo.players[0]
    plan = build_plan(
        demo,
        target,
        [sample_highlight()],
        HighlightOptions(weapons=("awp",), top=0),
    )
    assert plan["demo"]["map_name"] == "de_dust2"
    assert plan["demo"]["checksum"] == "abc123"
    assert plan["target"]["steamid"] == "76561198987445148"
    assert plan["totals"] == {"clips": 1, "kills": 2, "duration_seconds": 5.125}
    assert plan["highlights"][0]["index"] == 1
    assert plan["highlights"][0]["label"] == "DOUBLE KILL"
    assert plan["options"]["weapons"] == ["awp"]


def test_build_compilation_matches_csvg_shape(tmp_path: Path) -> None:
    demo = sample_demo()
    plan = build_plan(demo, demo.players[0], [sample_highlight()], HighlightOptions())
    compilation = build_compilation(
        plan,
        output_directory=tmp_path / "captures",
        base_file_name="raw",
        fps=30,
        width=1280,
        height=720,
        clip_options="NoHudDefault",
        playback_speed=0.5,
    )
    assert compilation["settings"]["concatenateClips"] is False
    assert compilation["settings"]["frameRate"] == 30
    assert compilation["settings"]["baseFileName"] == "raw"
    assert compilation["settings"]["outputDirectory"].endswith("/captures")
    clip = compilation["clips"][0]
    assert clip["playerSteamId"] == 76561198987445148
    assert clip["matchChecksum"] == "abc123"
    assert clip["demoFilePath"] == "C:/demos/sample.dem"
    assert clip["startTick"] == 0
    assert clip["endTick"] == 328
    assert clip["playerNameToSpectate"] == "Tinkles"
    assert clip["clipOptions"] == "NoHudDefault"
    assert clip["playbackSpeed"] == 0.5


def test_parse_steamid() -> None:
    assert parse_steamid("76561198987445148") == 76561198987445148
    assert parse_steamid("76561198987445148.0") == 76561198987445148
    assert parse_steamid("") == 0
    assert parse_steamid("not-a-number") == 0
