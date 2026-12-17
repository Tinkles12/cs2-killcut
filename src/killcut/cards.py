from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ACCENT = (255, 92, 31)
ACCENT_WARM = (255, 170, 64)


def _font_candidates(bold: bool) -> list[Path]:
    home = Path.home()
    windows_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    if os.name == "nt":
        names = (
            ["msyhbd.ttc", "simhei.ttf", "segoeuib.ttf", "arialbd.ttf"]
            if bold
            else ["msyh.ttc", "simsun.ttc", "segoeui.ttf", "arial.ttf"]
        )
        return [windows_dir / name for name in names]
    if os.uname().sysname == "Darwin":
        return [
            Path("/System/Library/Fonts/PingFang.ttc"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")
            if bold
            else Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
        ]
    candidates = [
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"),
        Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    users = home / ".local" / "share" / "fonts"
    if users.exists():
        candidates.extend(sorted(users.rglob("*.tt[cf]")))
    return candidates


@lru_cache(maxsize=8)
def _font_path(bold: bool) -> str | None:
    candidates = _font_candidates(bold)
    if not bold:
        candidates = candidates + _font_candidates(True)
    for path in candidates:
        if path and path.exists():
            return str(path)
    return None


@lru_cache(maxsize=256)
def _font(bold: bool, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = _font_path(bold)
    if path:
        try:
            return ImageFont.truetype(path, size=size, index=0)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # older Pillow
        return ImageFont.load_default()


def _fit_font(
    text: str,
    max_width: float,
    *,
    bold: bool,
    start_size: int,
    min_size: int = 12,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    size = max(min_size, start_size)
    while size > min_size:
        font = _font(bold, size)
        if font.getlength(text) <= max_width:
            return font
        size = max(min_size, int(size * 0.92))
    return _font(bold, min_size)


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _background(width: int, height: int, seed: int = 0) -> Image.Image:
    scale = height / 1080
    base = Image.new("RGB", (width, height), (7, 10, 15))
    draw = ImageDraw.Draw(base)
    top = (7, 11, 17)
    bottom = (16, 23, 32)
    for y in range(height):
        draw.line([(0, y), (width, y)], fill=_mix(top, bottom, y / max(1, height - 1)))

    overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    step = max(36, int(96 * scale))
    for x in range(0, width + step, step):
        od.line([(x, 0), (x, height)], fill=(255, 255, 255, 10), width=1)
    for y in range(0, height + step, step):
        od.line([(0, y), (width, y)], fill=(255, 255, 255, 9), width=1)

    # A warm wedge and a cool counter-wedge keep every card feeling like part of
    # the same visual package without needing any image assets.
    od.polygon(
        [
            (width * 0.72, height),
            (width, height),
            (width, height * 0.58),
            (width * 0.87, height * 0.66),
        ],
        fill=(*ACCENT, 36),
    )
    od.polygon(
        [
            (width * 0.79, height),
            (width, height),
            (width, height * 0.77),
        ],
        fill=(*ACCENT_WARM, 28),
    )
    od.rectangle([0, 0, width, max(4, int(6 * scale))], fill=(*ACCENT, 230))
    composite = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
    return composite


def render_title_card(
    path: str | Path,
    *,
    width: int,
    height: int,
    kicker: str,
    title: str,
    subtitle: str,
    footer: str,
    stat: str = "",
    stat_label: str = "",
) -> Path:
    """Render an opaque 16:9 title/outro card."""
    image = _background(width, height).convert("RGBA")
    draw = ImageDraw.Draw(image)
    scale = height / 1080
    margin = 96 * scale
    left = margin
    right = width - margin

    kicker_font = _font(True, max(16, int(25 * scale)))
    draw.text((left, 228 * scale), kicker, font=kicker_font, fill=ACCENT)

    stat_width = 440 * scale if stat else 0
    title_max_width = right - left - stat_width
    title_font = _fit_font(title, title_max_width, bold=True, start_size=int(150 * scale))
    title_y = 292 * scale
    title_box = draw.textbbox((left, title_y), title, font=title_font)
    draw.text((left, title_y), title, font=title_font, fill=(245, 247, 250))

    line_y = title_box[3] + 36 * scale
    draw.rectangle(
        [left, line_y, left + 150 * scale, line_y + 7 * scale],
        fill=ACCENT,
    )
    subtitle_font = _fit_font(
        subtitle,
        right - left,
        bold=False,
        start_size=int(34 * scale),
    )
    draw.text(
        (left, line_y + 34 * scale),
        subtitle,
        font=subtitle_font,
        fill=(188, 198, 211),
    )

    if stat:
        stat_font = _font(True, int(280 * scale))
        stat_box = draw.textbbox((0, 0), stat, font=stat_font)
        stat_w = stat_box[2] - stat_box[0]
        stat_x = right - stat_w
        stat_y = 318 * scale
        draw.text((stat_x, stat_y), stat, font=stat_font, fill=(*ACCENT, 230))
        label_font = _font(True, max(16, int(28 * scale)))
        label_w = draw.textlength(stat_label, font=label_font)
        draw.text(
            (right - label_w, stat_y + (stat_box[3] - stat_box[1]) + 26 * scale),
            stat_label,
            font=label_font,
            fill=(225, 230, 237),
        )

    footer_font = _font(False, max(13, int(21 * scale)))
    draw.text(
        (left, height - 92 * scale),
        footer,
        font=footer_font,
        fill=(126, 137, 151),
    )
    # Small registration-style marks at the bottom right.
    for index in range(4):
        x = right - (3 - index) * 24 * scale
        draw.rectangle(
            [x - 10 * scale, height - 92 * scale, x, height - 86 * scale],
            fill=ACCENT if index == 3 else (60, 69, 80),
        )

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(destination)
    return destination


def render_lower_third(
    path: str | Path,
    *,
    width: int,
    height: int,
    player: str,
    meta: str,
    weapon_line: str,
    counter: str,
) -> Path:
    """Render a transparent lower-third overlay for one gameplay clip."""
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    scale = height / 1080
    margin_x = 64 * scale
    margin_bottom = 68 * scale
    box_width = min(960 * scale, width - 2 * margin_x)
    box_height = 190 * scale
    x = (width - box_width) / 2
    y = height - margin_bottom - box_height

    # Soft offset shadow, then the panel itself.
    draw.rounded_rectangle(
        [x + 8 * scale, y + 10 * scale, x + box_width + 8 * scale, y + box_height + 10 * scale],
        radius=14 * scale,
        fill=(0, 0, 0, 110),
    )
    draw.rounded_rectangle(
        [x, y, x + box_width, y + box_height],
        radius=14 * scale,
        fill=(6, 9, 14, 222),
        outline=(255, 255, 255, 34),
        width=max(1, int(1 * scale)),
    )
    draw.rounded_rectangle(
        [x + 18 * scale, y + 26 * scale, x + 27 * scale, y + box_height - 26 * scale],
        radius=4 * scale,
        fill=(*ACCENT, 255),
    )

    text_x = x + 54 * scale
    name_max_width = box_width - (text_x - x) - 150 * scale
    name_font = _fit_font(player, name_max_width, bold=True, start_size=int(46 * scale))
    draw.text((text_x, y + 22 * scale), player, font=name_font, fill=(246, 248, 251))

    meta_font = _fit_font(meta, box_width - 84 * scale, bold=False, start_size=int(25 * scale))
    draw.text((text_x, y + 82 * scale), meta, font=meta_font, fill=(188, 198, 211))

    weapon_font = _fit_font(
        weapon_line,
        box_width - 84 * scale,
        bold=True,
        start_size=int(23 * scale),
    )
    draw.text((text_x, y + 128 * scale), weapon_line, font=weapon_font, fill=ACCENT_WARM)

    counter_font = _font(True, max(14, int(24 * scale)))
    counter_w = draw.textlength(counter, font=counter_font)
    draw.text(
        (x + box_width - counter_w - 28 * scale, y + 30 * scale),
        counter,
        font=counter_font,
        fill=(125, 136, 150),
    )

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination)
    return destination


def render_kill_banner(
    path: str | Path,
    *,
    width: int,
    height: int,
    player: str,
    victim: str,
    weapon: str,
    tags: list[str] | tuple[str, ...],
    index: int,
    total: int,
) -> Path:
    """Render a large, brief kill-confirmation banner for one kill."""
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    scale = height / 1080
    box_width = min(1120 * scale, width - 120 * scale)
    box_height = 168 * scale
    x = (width - box_width) / 2
    y = 64 * scale
    radius = 18 * scale
    badge_width = 214 * scale

    draw.rounded_rectangle(
        [x + 7 * scale, y + 10 * scale, x + box_width + 7 * scale, y + box_height + 10 * scale],
        radius=radius,
        fill=(0, 0, 0, 120),
    )
    draw.rounded_rectangle(
        [x, y, x + box_width, y + box_height],
        radius=radius,
        fill=(6, 9, 14, 238),
        outline=(255, 255, 255, 40),
        width=max(1, int(1.2 * scale)),
    )
    draw.rounded_rectangle(
        [x, y, x + badge_width, y + box_height],
        radius=radius,
        fill=(*ACCENT, 255),
    )
    # Keep the badge's right edge square while preserving its rounded left edge.
    draw.rectangle(
        [x + badge_width - radius, y, x + badge_width, y + box_height],
        fill=(*ACCENT, 255),
    )

    kill_font = _fit_font(
        "KILL",
        badge_width - 34 * scale,
        bold=True,
        start_size=int(64 * scale),
    )
    badge_center_y = y + box_height * (0.42 if total > 1 else 0.5)
    draw.text(
        (x + badge_width / 2, badge_center_y),
        "KILL",
        font=kill_font,
        fill=(255, 255, 255),
        anchor="mm",
    )
    small_font = _font(True, max(13, int(22 * scale)))
    badge_subtitle = f"{index}/{total}" if total > 1 else "CONFIRMED"
    draw.text(
        (x + badge_width / 2, y + box_height * 0.79),
        badge_subtitle,
        font=small_font,
        fill=(255, 255, 255),
        anchor="mm",
    )

    text_x = x + badge_width + 36 * scale
    text_max_width = x + box_width - 30 * scale - text_x
    top_line = f"{player}  //  {weapon}"
    top_font = _fit_font(top_line, text_max_width, bold=False, start_size=int(26 * scale))
    draw.text(
        (text_x, y + 20 * scale),
        top_line,
        font=top_font,
        fill=(188, 198, 211),
    )
    victim_font = _fit_font(
        victim,
        text_max_width,
        bold=True,
        start_size=int(54 * scale),
    )
    draw.text(
        (text_x, y + 57 * scale),
        victim,
        font=victim_font,
        fill=(246, 248, 251),
    )
    detail = " · ".join(tags) if tags else "ELIMINATED"
    detail_font = _fit_font(
        detail,
        text_max_width,
        bold=True,
        start_size=int(23 * scale),
    )
    draw.text(
        (text_x, y + 122 * scale),
        detail,
        font=detail_font,
        fill=ACCENT_WARM,
    )

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination)
    return destination


def render_hitmarker(path: str | Path, *, width: int, height: int) -> Path:
    """Render a transparent full-frame hitmarker centered on the screen."""
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    scale = height / 1080
    cx = width / 2
    cy = height / 2
    inner = 12 * scale
    outer = 38 * scale
    for sx, sy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
        points = [
            (cx + sx * inner, cy + sy * inner),
            (cx + sx * outer, cy + sy * outer),
        ]
        draw.line(points, fill=(0, 0, 0, 145), width=max(2, int(7 * scale)))
        draw.line(points, fill=(255, 255, 255, 255), width=max(1, int(3 * scale)))
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination)
    return destination


def render_kill_flash(path: str | Path, *, width: int, height: int) -> Path:
    """Render a brief, translucent white screen flash."""
    image = Image.new("RGBA", (width, height), (255, 255, 255, 28))
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    image.save(destination)
    return destination
