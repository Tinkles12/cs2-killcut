from __future__ import annotations

import argparse
import platform
import re
import sys
from importlib import metadata
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .demo import default_player, parse_demo, resolve_player
from .editor import choose_encoder, has_png_decoder
from .errors import KillCutError
from .highlights import build_highlights, select_highlights, weapon_label
from .planning import (
    HighlightOptions,
    build_plan,
)
from .render import RenderOptions, render_video
from .tools import discover_tools, run_command

HUD_PRESETS = {
    "minimal": "NoHudDefault",
    "full": "Default",
    "clean": "TrueViewEnabled,XrayEnabled",
    "none": "TrueViewEnabled",
}


def _normalize_weapons(values: Sequence[str] | None) -> tuple[str, ...]:
    result: list[str] = []
    for value in values or ():
        for part in value.split(","):
            normalized = part.strip().lower()
            if normalized and normalized not in result:
                result.append(normalized)
    return tuple(result)


def _slug(value: str) -> str:
    slug = re.sub(r"[^\w\-]+", "_", value, flags=re.UNICODE).strip("_")
    return slug[:48] or "player"


def _format_seconds(seconds: float) -> str:
    rounded = int(round(seconds))
    minutes, remaining = divmod(rounded, 60)
    return f"{minutes}:{remaining:02d}"


def add_highlight_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--player",
        "-p",
        help="Player name or SteamID. Default: the top fragger (optionally filtered by --weapon).",
    )
    parser.add_argument(
        "--weapon",
        "-w",
        action="append",
        metavar="NAME",
        help="Only include kills made with this weapon, e.g. awp. Repeat for multiple weapons.",
    )
    parser.add_argument(
        "--chain-gap",
        type=float,
        default=8.0,
        help="Merge kills in the same round when they are at most this many seconds apart (default 8).",
    )
    parser.add_argument(
        "--pre",
        type=float,
        default=4.0,
        help="Seconds of gameplay before the first kill (default 4).",
    )
    parser.add_argument(
        "--post",
        type=float,
        default=2.0,
        help="Seconds of gameplay after the last kill (default 2).",
    )
    parser.add_argument(
        "--min-kills",
        type=int,
        default=1,
        help="Drop highlights with fewer than this many kills (default 1).",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=12,
        help="Keep the N highest-scoring highlights, in chronological order; 0 means all (default 12).",
    )


def _make_plan(args: argparse.Namespace) -> tuple[Any, PlayerChoice, list[Any], dict[str, Any]]:
    weapons = _normalize_weapons(args.weapon)
    print(f"Parsing {args.demo} ...", flush=True)
    demo = parse_demo(args.demo)
    if args.player:
        target = resolve_player(demo, args.player)
        selected_by = "manual"
    else:
        target = default_player(demo, weapons)
        selected_by = "auto (top fragger)"
    target_kills = [
        kill
        for kill in demo.kills
        if (kill.attacker_steamid or kill.attacker_name)
        == (target.steamid or target.name)
        and (not weapons or kill.weapon.lower() in weapons)
    ]
    candidates = build_highlights(
        target_kills,
        demo.rounds,
        chain_gap=args.chain_gap,
        pre=args.pre,
        post=args.post,
        min_kills=args.min_kills,
        tickrate=demo.tickrate,
    )
    selected = select_highlights(candidates, args.top)
    options = HighlightOptions(
        chain_gap=args.chain_gap,
        pre=args.pre,
        post=args.post,
        min_kills=args.min_kills,
        top=args.top,
        weapons=weapons,
        tickrate=demo.tickrate,
    )
    plan = build_plan(demo, target, selected, options)
    return demo, PlayerChoice(target, selected_by), selected, plan


class PlayerChoice:
    def __init__(self, player: Any, selected_by: str) -> None:
        self.player = player
        self.selected_by = selected_by


def _print_plan_summary(plan: dict[str, Any], selected_by: str) -> None:
    demo = plan["demo"]
    target = plan["target"]
    totals = plan["totals"]
    options = plan["options"]
    print()
    print(
        f"Map: {demo.get('map_name') or 'unknown'} · "
        f"{demo.get('rounds')} rounds · {demo.get('total_kills')} kills"
    )
    print(
        f"Player: {target['name']} "
        f"({target.get('steamid') or 'no SteamID'}) · {target['kills']} kills"
        + (f" · {target['awp_kills']} AWP" if target.get("awp_kills") else "")
        + f" · selected by {selected_by}"
    )
    weapon_bit = (
        f" · weapon filter: {', '.join(weapon_label(item) for item in options['weapons'])}"
        if options.get("weapons")
        else ""
    )
    print(
        f"Highlights: {totals['clips']} clips · {totals['kills']} kills · "
        f"{_format_seconds(totals['duration_seconds'])} of gameplay{weapon_bit}"
    )
    print(
        f"Options: chain-gap={options['chain_gap_seconds']}s "
        f"pre={options['pre_seconds']}s post={options['post_seconds']}s "
        f"min-kills={options['min_kills']} top={options['top']}"
    )
    if not plan["highlights"]:
        print("No highlights matched the current options.")
        return
    print()
    print(f"{'#':>3}  {'R':>2}  {'CLIP':<12}  {'KILLS':>5}  {'LENGTH':>7}  {'START':>7}  WEAPONS")
    for item in plan["highlights"]:
        print(
            f"{item['index']:>3}  {item['round']:>2}  {item['label']:<12}  "
            f"{item['kill_count']:>5}  {item['duration_seconds']:>6.1f}s  "
            f"{item['start_tick'] / demo['tickrate']:>6.1f}s  {weapons_summary_from_dict(item)}"
        )


def weapons_summary_from_dict(item: dict[str, Any]) -> str:
    line = " + ".join(weapon_label(weapon) for weapon in item.get("weapons", []))
    if item.get("tags"):
        line += " · " + " · ".join(item["tags"])
    return line


def cmd_plan(args: argparse.Namespace) -> int:
    demo, choice, selected, plan = _make_plan(args)
    _print_plan_summary(plan, choice.selected_by)
    if args.json:
        destination = Path(args.json).expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        import json

        destination.write_text(
            json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"\nPlan written to {destination}")
    if not selected:
        return 2
    return 0


def cmd_players(args: argparse.Namespace) -> int:
    print(f"Parsing {args.demo} ...", flush=True)
    demo = parse_demo(args.demo)
    print(
        f"\n{demo.map_name or 'CS2'} · {len(demo.rounds)} rounds · "
        f"{demo.total_kills} player kills"
    )
    print(f"\n{'PLAYER':<28} {'STEAMID':<19} {'KILLS':>5} {'AWP':>4} {'HS':>4}")
    for player in demo.players:
        print(
            f"{player.name[:28]:<28} {player.steamid:<19} "
            f"{player.kills:>5} {player.awp_kills:>4} {player.headshot_kills:>4}"
        )
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    demo, choice, selected, plan = _make_plan(args)
    _print_plan_summary(plan, choice.selected_by)
    if not selected:
        print("\nNo highlights matched the current options.", file=sys.stderr)
        return 2
    if args.clip_options and args.hud:
        print("warning: --clip-options overrides --hud", file=sys.stderr)
    clip_options = args.clip_options or HUD_PRESETS[args.hud]
    output = (
        Path(args.out).expanduser().resolve()
        if args.out
        else (
            Path("out").resolve()
            / f"{demo.path.stem}_{_slug(plan['target']['name'])}.mp4"
        )
    )
    work_dir = (
        Path(args.work_dir).expanduser().resolve()
        if args.work_dir
        else output.parent / f"{demo.path.stem}_{_slug(plan['target']['name'])}_work"
    )
    toolchain = discover_tools(
        csvg=args.csvg,
        ffmpeg=args.ffmpeg,
        ffprobe=args.ffprobe,
        cs2_root=args.cs2_root,
        steam_dir=args.steam_dir,
    )
    options = RenderOptions(
        output=output,
        work_dir=work_dir,
        width=args.width,
        height=args.height,
        fps=args.fps,
        clip_options=clip_options,
        playback_speed=args.speed,
        title=args.title or "",
        music=Path(args.music).expanduser().resolve() if args.music else None,
        skip_capture=args.skip_capture,
        skip_edit=args.skip_edit,
        no_intro=args.no_intro,
        no_outro=args.no_outro,
        capture_provider=args.capture_provider,
        force_csvg=args.force,
        encoder=args.encoder,
        kill_hitmarker=not args.no_kill_feedback,
        kill_banner=args.kill_banner and not args.no_kill_feedback,
        kill_flash=args.kill_flash and not args.no_kill_feedback,
        kill_sound=args.kill_sound and not args.no_kill_feedback,
    )
    result = render_video(plan, toolchain, options)
    if args.skip_edit:
        print(f"\nCapture complete. Work directory: {work_dir}")
        return 0
    print(f"\nDone: {result}")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    print(f"cs2-killcut {__version__}")
    print(f"Python {platform.python_version()} on {platform.platform()}")
    for package in ("demoparser2", "pandas", "Pillow"):
        try:
            version = metadata.version(package)
        except metadata.PackageNotFoundError:
            version = "MISSING"
        print(f"  {package:<12} {version}")
    toolchain = discover_tools(
        csvg=args.csvg,
        ffmpeg=args.ffmpeg,
        ffprobe=args.ffprobe,
        cs2_root=args.cs2_root,
        steam_dir=args.steam_dir,
    )
    print(f"  csvg         {toolchain.csvg or 'MISSING'}")
    print(f"  ffmpeg       {toolchain.ffmpeg or 'MISSING'}")
    print(f"  ffprobe      {toolchain.ffprobe or 'MISSING'}")
    print(f"  steam        {toolchain.steam_dir or 'not found'}")
    print(f"  CS2          {toolchain.cs2_root or 'not found'}")
    missing = False
    if not toolchain.csvg:
        print("  ! CSVG is required to capture clips from CS2.")
        missing = True
    if not toolchain.ffmpeg or not toolchain.ffprobe:
        print("  ! FFmpeg and ffprobe are required to edit the final video.")
        missing = True
    if toolchain.ffmpeg:
        try:
            encoder = choose_encoder(toolchain)
        except KillCutError as exc:
            print(f"  ! {exc}")
            missing = True
        else:
            print(f"  H.264 encoder {encoder.name}")
        if not has_png_decoder(toolchain):
            print("  ! FFmpeg has no PNG decoder; title cards and lower-thirds will fail.")
            missing = True
    if toolchain.csvg and not args.no_csvg_doctor:
        print("\nRunning CSVG diagnostics...\n")
        try:
            code = run_command(
                [toolchain.csvg, "doctor"],
                cwd=toolchain.csvg.parent,
                env=toolchain.environment(),
                echo=True,
            )
        except KillCutError as exc:
            print(f"Could not run csvg doctor: {exc}", file=sys.stderr)
            missing = True
        else:
            if code != 0:
                print(f"csvg doctor exited with {code}", file=sys.stderr)
                missing = True
    if missing:
        print("\nSome checks need attention. Run scripts/setup.ps1 or install the missing tools.")
        return 1
    print("\nEnvironment looks ready.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="killcut",
        description="Turn a CS2 .dem file into an automatically edited kill highlight reel.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    players = subparsers.add_parser(
        "players",
        help="List players with kills and AWP counts in a demo.",
    )
    players.add_argument("demo", help="Path to a .dem file")
    players.set_defaults(func=cmd_players)

    plan = subparsers.add_parser(
        "plan",
        help="Analyze a demo and print the highlight plan without recording.",
    )
    plan.add_argument("demo", help="Path to a .dem file")
    add_highlight_arguments(plan)
    plan.add_argument("--json", metavar="PATH", help="Write the full plan as JSON.")
    plan.set_defaults(func=cmd_plan)

    render = subparsers.add_parser(
        "render",
        help="Capture highlights with CS2 and edit the final video.",
    )
    render.add_argument("demo", help="Path to a .dem file")
    add_highlight_arguments(render)
    render.add_argument("--out", metavar="PATH", help="Output MP4 (default: out/<demo>_<player>.mp4).")
    render.add_argument(
        "--work-dir",
        metavar="PATH",
        help="Working directory for captures and edit files (default: <out stem>_work).",
    )
    render.add_argument("--music", metavar="PATH", help="Optional background music file.")
    render.add_argument("--title", help="Override the player/title shown on the intro card.")
    render.add_argument("--speed", type=float, default=1.0, help="Playback speed (0.5 = slow motion).")
    render.add_argument("--fps", type=int, default=60, help="Output frame rate (default 60).")
    render.add_argument("--width", type=int, default=1920, help="Output width (default 1920).")
    render.add_argument("--height", type=int, default=1080, help="Output height (default 1080).")
    render.add_argument(
        "--hud",
        choices=sorted(HUD_PRESETS),
        default="full",
        help="HUD preset: full (default, native HUD + kill feed), minimal, clean, none.",
    )
    render.add_argument(
        "--clip-options",
        metavar="FLAGS",
        help="Raw CSVG clipOptions flags, e.g. 'TrueViewEnabled,HudEnabled'.",
    )
    render.add_argument(
        "--no-kill-feedback",
        action="store_true",
        help="Disable the custom hitmarker and any optional kill effects.",
    )
    render.add_argument(
        "--kill-banner",
        action="store_true",
        help="Add the large KILL banner on each kill (off by default).",
    )
    render.add_argument(
        "--kill-flash",
        action="store_true",
        help="Add a brief flash on each kill (off by default).",
    )
    render.add_argument(
        "--kill-sound",
        action="store_true",
        help="Add the synthesized kill-confirm sound (off by default).",
    )
    render.add_argument("--no-intro", action="store_true", help="Skip the intro card.")
    render.add_argument("--no-outro", action="store_true", help="Skip the outro card.")
    render.add_argument(
        "--skip-capture",
        action="store_true",
        help="Reuse previously captured clips in the work directory.",
    )
    render.add_argument(
        "--skip-edit",
        action="store_true",
        help="Stop after CS2 capture; do not run FFmpeg editing.",
    )
    render.add_argument(
        "--capture-provider",
        default="InEngine",
        help="CSVG capture provider (default InEngine).",
    )
    render.add_argument("--force", action="store_true", help="Pass --force to CSVG's compatibility check.")
    render.add_argument(
        "--encoder",
        choices=["auto", "libx264", "h264_nvenc"],
        default="auto",
        help="Final video encoder (default auto: libx264, then h264_nvenc).",
    )
    render.add_argument("--csvg", metavar="PATH", help="Path to csvg executable or its folder.")
    render.add_argument("--ffmpeg", metavar="PATH", help="Path to ffmpeg executable or its folder.")
    render.add_argument("--ffprobe", metavar="PATH", help="Path to ffprobe executable.")
    render.add_argument("--cs2-root", metavar="PATH", help="Override CS2 installation folder.")
    render.add_argument("--steam-dir", metavar="PATH", help="Override Steam installation folder.")
    render.set_defaults(func=cmd_render)

    doctor = subparsers.add_parser(
        "doctor",
        help="Check Python dependencies, FFmpeg, CSVG, CS2 and Steam.",
    )
    doctor.add_argument("--csvg", metavar="PATH", help="Path to csvg executable or its folder.")
    doctor.add_argument("--ffmpeg", metavar="PATH", help="Path to ffmpeg executable or its folder.")
    doctor.add_argument("--ffprobe", metavar="PATH", help="Path to ffprobe executable.")
    doctor.add_argument("--cs2-root", metavar="PATH", help="Override CS2 installation folder.")
    doctor.add_argument("--steam-dir", metavar="PATH", help="Override Steam installation folder.")
    doctor.add_argument(
        "--no-csvg-doctor",
        action="store_true",
        help="Do not run csvg doctor's own CS2/Steam checks.",
    )
    doctor.set_defaults(func=cmd_doctor)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KillCutError as exc:
        print(f"\nerror: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
