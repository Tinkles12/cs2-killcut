from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from .cards import (
    render_hitmarker,
    render_kill_banner,
    render_kill_flash,
    render_lower_third,
    render_title_card,
)
from .editor import (
    TimedOverlay,
    choose_encoder,
    concat_segments,
    has_png_decoder,
    mix_music,
    normalize_clip,
    probe_media,
    render_title_clip,
)
from .errors import KillCutError
from .feedback import build_kill_cues, schedule_banners, write_kill_sound
from .highlights import weapon_label
from .planning import build_compilation
from .tools import Toolchain, run_command


@dataclass
class RenderOptions:
    output: Path
    work_dir: Path
    width: int = 1920
    height: int = 1080
    fps: int = 60
    clip_options: str = "NoHudDefault"
    playback_speed: float = 1.0
    title: str = ""
    music: Path | None = None
    skip_capture: bool = False
    skip_edit: bool = False
    no_intro: bool = False
    no_outro: bool = False
    capture_provider: str = "InEngine"
    force_csvg: bool = False
    encoder: str = "auto"
    kill_hitmarker: bool = True
    kill_banner: bool = False
    kill_flash: bool = False
    kill_sound: bool = False


def map_label(map_name: str) -> str:
    value = map_name.strip()
    for prefix in ("de_", "cs_", "ar_"):
        if value.lower().startswith(prefix):
            value = value[len(prefix) :]
            break
    return value.replace("_", " ").upper() or "CS2"


def _find_captures(capture_dir: Path, base_name: str) -> list[Path]:
    return sorted(capture_dir.glob(f"{base_name}_*.mp4"))


def _clear_old_captures(capture_dir: Path, base_name: str) -> None:
    if not capture_dir.exists():
        return
    for path in capture_dir.glob(f"{base_name}*.mp4"):
        path.unlink()


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _capture_signature(compilation: dict) -> dict:
    settings = compilation.get("settings", {})
    return {
        "frameRate": settings.get("frameRate"),
        "width": settings.get("width"),
        "height": settings.get("height"),
        "captureAudio": settings.get("captureAudio"),
        "baseFileName": settings.get("baseFileName"),
        "clips": compilation.get("clips", []),
    }


def _highlight_weapon_line(item: dict) -> str:
    parts = [weapon_label(weapon) for weapon in item.get("weapons", [])]
    line = " + ".join(parts)
    tags = item.get("tags") or []
    if tags:
        line += " · " + " · ".join(tags)
    return line


def overlay_window(
    item: dict,
    start_tick: int,
    duration: float,
    *,
    tickrate: float,
    speed: float,
) -> tuple[float, float] | None:
    """Return the lower-third visibility window relative to clip start."""
    ticks = [int(kill["tick"]) for kill in item.get("kills", []) if "tick" in kill]
    if not ticks or duration <= 0 or tickrate <= 0 or speed <= 0:
        return None
    first = (min(ticks) - start_tick) / tickrate / speed
    last = (max(ticks) - start_tick) / tickrate / speed
    start = max(0.15, first - 1.25)
    end = min(duration - 0.15, last + 1.8)
    if end <= start + 0.2:
        return None
    return start, end


def render_video(
    plan: dict,
    toolchain: Toolchain,
    options: RenderOptions,
) -> Path | None:
    """Capture clips (unless skipped) and edit the final highlight reel."""
    output = options.output.resolve()
    work_dir = options.work_dir.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    captures_dir = work_dir / "captures"
    logs_dir = work_dir / "logs"
    edit_dir = work_dir / "edit"
    cards_dir = edit_dir / "cards"
    clips_dir = edit_dir / "clips"
    feedback_dir = edit_dir / "kill_feedback"
    captures_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    cards_dir.mkdir(parents=True, exist_ok=True)
    clips_dir.mkdir(parents=True, exist_ok=True)
    feedback_dir.mkdir(parents=True, exist_ok=True)
    _write_json(work_dir / "analysis.json", plan)

    highlights = plan.get("highlights", [])
    expected = len(highlights)
    if expected == 0:
        raise KillCutError("The plan contains no highlights.")
    if options.music and not options.music.exists():
        raise KillCutError(f"Music file not found: {options.music}")
    if options.playback_speed <= 0:
        raise KillCutError("Playback speed must be greater than zero.")

    encoder = None
    if not options.skip_edit:
        toolchain.require_ffmpeg()
        encoder = choose_encoder(toolchain, options.encoder)
        if not has_png_decoder(toolchain):
            raise KillCutError(
                "This FFmpeg build has no PNG decoder. KillCut's title cards and "
                "player lower-thirds are PNG images, so a full FFmpeg build is "
                "required (the one from scripts/setup.ps1 works)."
            )

    base_name = "killcut_raw"
    compilation = build_compilation(
        plan,
        output_directory=captures_dir,
        base_file_name=base_name,
        fps=options.fps,
        width=options.width,
        height=options.height,
        clip_options=options.clip_options,
        playback_speed=options.playback_speed,
    )
    compilation_path = work_dir / "csvg-compilation.json"
    if options.skip_capture and not compilation_path.exists():
        raise KillCutError(
            f"No capture record found in {work_dir}. Run once without --skip-capture first."
        )
    if options.skip_capture:
        try:
            previous = json.loads(compilation_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            previous = None
        if previous is not None and _capture_signature(previous) != _capture_signature(compilation):
            raise KillCutError(
                "The reused work directory was captured with different timing, "
                "HUD options or quality settings. Use a new --work-dir, or omit "
                "--skip-capture to record this plan."
            )
    _write_json(compilation_path, compilation)

    if not options.skip_capture:
        csvg = toolchain.require_csvg()
        _clear_old_captures(captures_dir, base_name)
        command: list[str | Path] = [
            csvg,
            "generate",
            "--file",
            compilation_path,
        ]
        if options.capture_provider:
            command += ["--capture-provider", options.capture_provider]
        if options.force_csvg:
            command.append("--force")
        print("Starting CS2 capture (CSVG). This launches CS2 and may take a while...")
        try:
            return_code = run_command(
                command,
                cwd=csvg.parent,
                env=toolchain.environment(),
                log_path=logs_dir / "capture.log",
            )
        except KeyboardInterrupt:
            raise
        if return_code != 0:
            raise KillCutError(
                "CSVG capture failed. Check the log at "
                f"{logs_dir / 'capture.log'}. If CS2 or the capture plugin crashed, "
                f"restore the game files with: \"{csvg}\" restore --all. "
                "Make sure the current user can write the CS2 installation folder, "
                "and run outside a restricted sandbox or low-integrity process."
            )

    clip_files = _find_captures(captures_dir, base_name)
    if len(clip_files) != expected:
        raise KillCutError(
            f"Expected {expected} captured clips but found {len(clip_files)} in "
            f"{captures_dir}. Check {logs_dir / 'capture.log'}."
        )
    print(f"Captured {len(clip_files)} clips in {captures_dir}")
    if options.skip_edit:
        return None

    # Avoid leaving banners, hitmarkers or feedback audio from an earlier edit
    # when those effects have since been disabled.
    for directory in (cards_dir, clips_dir, feedback_dir):
        for old_file in directory.glob("*"):
            if old_file.is_file():
                old_file.unlink()

    print(f"Video encoder: {encoder.name}")
    hitmarker_asset: Path | None = None
    flash_asset: Path | None = None
    if options.kill_hitmarker:
        hitmarker_asset = render_hitmarker(
            feedback_dir / "hitmarker.png",
            width=options.width,
            height=options.height,
        )
    if options.kill_flash:
        flash_asset = render_kill_flash(
            feedback_dir / "kill_flash.png",
            width=options.width,
            height=options.height,
        )
    segments: list[Path] = []
    total = expected

    if not options.no_intro:
        target_name = plan["target"]["name"]
        title = options.title.strip() or target_name
        selected_kills = plan["totals"]["kills"]
        subtitle_bits = [
            map_label(plan["demo"].get("map_name", "")),
            f"{selected_kills} KILL{'S' if selected_kills != 1 else ''}",
            f"{plan['totals']['clips']} CLIP{'S' if plan['totals']['clips'] != 1 else ''}",
        ]
        intro_png = render_title_card(
            cards_dir / "intro.png",
            width=options.width,
            height=options.height,
            kicker="CS2 // HIGHLIGHT REEL",
            title=title,
            subtitle=" · ".join(subtitle_bits),
            footer="AUTO-GENERATED WITH CS2 KILLCUT",
            stat=str(selected_kills),
            stat_label="KILLS",
        )
        segments.append(
            render_title_clip(
                toolchain,
                intro_png,
                edit_dir / "intro.mp4",
                width=options.width,
                height=options.height,
                fps=options.fps,
                duration=2.6,
                encoder=encoder,
                log_path=logs_dir / "edit.log",
            )
        )

    for index, (item, capture_path) in enumerate(zip(highlights, clip_files), start=1):
        print(f"Editing clip {index}/{total}: round {item['round']} · {item['label']}")
        info = probe_media(toolchain, capture_path)
        if info.duration <= 0:
            raise KillCutError(f"Could not read the duration of captured clip {capture_path}")
        lower_third = render_lower_third(
            cards_dir / f"clip_{index:03d}.png",
            width=options.width,
            height=options.height,
            player=plan["target"]["name"],
            meta=f"ROUND {int(item['round']):02d} · {item['label']}",
            weapon_line=_highlight_weapon_line(item) or "KILL",
            counter=f"{index:02d}/{total:02d}",
        )
        tickrate = float(plan["demo"].get("tickrate") or 64.0)
        overlays: list[TimedOverlay] = []
        window = overlay_window(
            item,
            int(item["start_tick"]),
            info.duration,
            tickrate=tickrate,
            speed=options.playback_speed,
        )
        if window:
            overlays.append(TimedOverlay(lower_third, window[0], window[1]))

        sfx_path: Path | None = None
        wants_cues = any(
            (
                options.kill_hitmarker,
                options.kill_banner,
                options.kill_flash,
                options.kill_sound,
            )
        )
        if wants_cues:
            cues = build_kill_cues(
                item,
                int(item["start_tick"]),
                tickrate=tickrate,
                speed=options.playback_speed,
                duration=info.duration,
            )
            if options.kill_banner:
                for cue, banner_window in zip(cues, schedule_banners(cues, info.duration)):
                    if banner_window is None:
                        continue
                    banner = render_kill_banner(
                        feedback_dir / f"clip_{index:03d}_kill_{cue.index:02d}.png",
                        width=options.width,
                        height=options.height,
                        player=plan["target"]["name"],
                        victim=cue.victim,
                        weapon=cue.weapon,
                        tags=cue.tags,
                        index=cue.index,
                        total=cue.total,
                    )
                    overlays.append(
                        TimedOverlay(banner, banner_window[0], banner_window[1])
                    )
            if options.kill_hitmarker:
                for cue in cues:
                    hitmarker_start = max(0.0, cue.time - 0.02)
                    hitmarker_end = min(info.duration - 0.05, cue.time + 0.22)
                    if hitmarker_asset is not None and hitmarker_end > hitmarker_start:
                        overlays.append(
                            TimedOverlay(hitmarker_asset, hitmarker_start, hitmarker_end)
                        )
            if options.kill_flash:
                for cue in cues:
                    flash_start = max(0.0, cue.time - 0.02)
                    flash_end = min(info.duration - 0.02, cue.time + 0.045)
                    if flash_asset is not None and flash_end > flash_start:
                        overlays.append(TimedOverlay(flash_asset, flash_start, flash_end))
            if options.kill_sound and cues:
                sfx_path = write_kill_sound(
                    feedback_dir / f"clip_{index:03d}_kill.wav",
                    cues,
                    info.duration,
                )
        normalized = normalize_clip(
            toolchain,
            capture_path,
            clips_dir / f"clip_{index:03d}.mp4",
            width=options.width,
            height=options.height,
            fps=options.fps,
            duration=info.duration,
            overlays=overlays,
            has_audio=info.has_audio,
            kill_sfx=sfx_path,
            encoder=encoder,
            log_path=logs_dir / "edit.log",
        )
        segments.append(normalized)

    if not options.no_outro:
        outro_png = render_title_card(
            cards_dir / "outro.png",
            width=options.width,
            height=options.height,
            kicker="CS2 // KILLCUT",
            title="GG",
            subtitle="THANKS FOR WATCHING",
            footer="BUILT FROM A .DEM FILE",
        )
        segments.append(
            render_title_clip(
                toolchain,
                outro_png,
                edit_dir / "outro.mp4",
                width=options.width,
                height=options.height,
                fps=options.fps,
                duration=2.0,
                encoder=encoder,
                log_path=logs_dir / "edit.log",
            )
        )

    print("Concatenating segments...")
    master = edit_dir / "master.mp4"
    concat_segments(
        toolchain,
        segments,
        master,
        encoder=encoder,
        log_path=logs_dir / "edit.log",
    )
    master_info = probe_media(toolchain, master)
    output.parent.mkdir(parents=True, exist_ok=True)
    if options.music:
        print(f"Mixing background music: {options.music}")
        mix_music(
            toolchain,
            master,
            options.music,
            output,
            duration=master_info.duration,
            log_path=logs_dir / "edit.log",
        )
    else:
        shutil.copyfile(master, output)
    return output
