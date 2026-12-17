from __future__ import annotations

from killcut.cli import build_parser


def test_render_defaults_use_native_hud_and_optional_custom_effects() -> None:
    args = build_parser().parse_args(["render", "demo.dem"])
    assert args.hud == "full"
    assert args.no_kill_feedback is False
    assert args.kill_banner is False
    assert args.kill_flash is False
    assert args.kill_sound is False
