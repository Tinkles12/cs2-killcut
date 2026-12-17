from __future__ import annotations

from pathlib import Path

from PIL import Image

from killcut.cards import (
    render_hitmarker,
    render_kill_banner,
    render_kill_flash,
    render_lower_third,
    render_title_card,
)


def test_title_and_lower_third_cards_are_rendered(tmp_path: Path) -> None:
    intro = render_title_card(
        tmp_path / "intro.png",
        width=640,
        height=360,
        kicker="CS2 // HIGHLIGHT REEL",
        title="Tinkles",
        subtitle="DUST2 · 17 KILLS · 16 CLIPS",
        footer="AUTO-GENERATED WITH CS2 KILLCUT",
        stat="17",
        stat_label="KILLS",
    )
    overlay = render_lower_third(
        tmp_path / "clip.png",
        width=640,
        height=360,
        player="Tinkles",
        meta="ROUND 03 · DOUBLE KILL",
        weapon_line="AWP + AWP · NO-SCOPE",
        counter="01/16",
    )
    with Image.open(intro) as image:
        assert image.size == (640, 360)
        assert image.mode == "RGB"
    with Image.open(overlay) as image:
        assert image.size == (640, 360)
        assert image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] == 0


def test_kill_feedback_assets_are_rendered(tmp_path: Path) -> None:
    banner = render_kill_banner(
        tmp_path / "banner.png",
        width=1280,
        height=720,
        player="Tinkles",
        victim="Shy`",
        weapon="AWP",
        tags=("HEADSHOT", "NO-SCOPE"),
        index=2,
        total=2,
    )
    hitmarker = render_hitmarker(tmp_path / "hitmarker.png", width=1280, height=720)
    flash = render_kill_flash(tmp_path / "flash.png", width=1280, height=720)
    with Image.open(banner) as image:
        assert image.size == (1280, 720)
        assert image.mode == "RGBA"
        assert image.getbbox() is not None
    with Image.open(hitmarker) as image:
        assert image.size == (1280, 720)
        assert image.mode == "RGBA"
        box = image.getbbox()
        assert box is not None
        assert box[2] - box[0] < 80
        assert box[3] - box[1] < 80
    with Image.open(flash) as image:
        assert image.size == (1280, 720)
        assert image.mode == "RGBA"
        assert image.getpixel((100, 100))[3] == 28
