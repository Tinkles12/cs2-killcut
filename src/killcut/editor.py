from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .errors import KillCutError
from .tools import Toolchain, ffprobe_json, run_capture, run_quiet


@dataclass(frozen=True)
class MediaInfo:
    duration: float
    has_audio: bool
    width: int = 0
    height: int = 0


@dataclass(frozen=True)
class VideoEncoder:
    name: str
    codec_args: tuple[str, ...]


@dataclass(frozen=True)
class TimedOverlay:
    path: Path
    start: float
    end: float


def has_png_decoder(toolchain: Toolchain) -> bool:
    ffmpeg, _ = toolchain.require_ffmpeg()
    output = run_capture(
        [ffmpeg, "-hide_banner", "-decoders"],
        env=toolchain.environment(),
    )
    for line in output.splitlines():
        if re.search(r"(?<![\w])png(?![\w])", line):
            return True
    return False


def choose_encoder(toolchain: Toolchain, requested: str = "auto") -> VideoEncoder:
    """Pick an H.264 encoder that the local FFmpeg actually advertises."""
    ffmpeg, _ = toolchain.require_ffmpeg()
    output = run_capture(
        [ffmpeg, "-hide_banner", "-encoders"],
        env=toolchain.environment(),
    )
    available: set[str] = set()
    for line in output.splitlines():
        for name in ("libx264", "h264_nvenc"):
            if re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", line):
                available.add(name)
    candidates = (
        ["libx264", "h264_nvenc"]
        if requested == "auto"
        else [requested]
    )
    for name in candidates:
        if name not in available:
            continue
        if name == "libx264":
            return VideoEncoder(
                name=name,
                codec_args=("-c:v", "libx264", "-preset", "veryfast", "-crf", "18"),
            )
        return VideoEncoder(
            name=name,
            codec_args=("-c:v", "h264_nvenc", "-preset", "medium", "-cq", "19"),
        )
    raise KillCutError(
        "No supported H.264 encoder found in FFmpeg "
        f"(requested: {requested}; available: {', '.join(sorted(available)) or 'none'}). "
        "Install a full FFmpeg build with libx264, or use --encoder h264_nvenc."
    )


def probe_media(toolchain: Toolchain, path: str | Path) -> MediaInfo:
    _, ffprobe = toolchain.require_ffmpeg()
    info = ffprobe_json(ffprobe, Path(path))
    duration = 0.0
    try:
        duration = float(info.get("format", {}).get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    streams = info.get("streams", [])
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
    video = next(
        (stream for stream in streams if stream.get("codec_type") == "video"),
        {},
    )
    return MediaInfo(
        duration=duration,
        has_audio=has_audio,
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
    )


def _fade_pair(duration: float, fade_in: float, fade_out: float) -> tuple[float, float, float]:
    fade_in = max(0.02, min(fade_in, duration * 0.25))
    fade_out = max(0.02, min(fade_out, duration * 0.25))
    out_start = max(0.0, duration - fade_out)
    return fade_in, out_start, fade_out


def normalize_clip(
    toolchain: Toolchain,
    source: str | Path,
    destination: str | Path,
    *,
    width: int,
    height: int,
    fps: int,
    duration: float,
    overlays: Sequence[TimedOverlay] = (),
    has_audio: bool = True,
    kill_sfx: str | Path | None = None,
    encoder: VideoEncoder | None = None,
    log_path: Path | None = None,
) -> Path:
    """Normalize one clip, adding timed overlays and optional kill-confirm audio."""
    ffmpeg, _ = toolchain.require_ffmpeg()
    encoder = encoder or choose_encoder(toolchain)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fade_in, fade_out_start, fade_out = _fade_pair(duration, 0.18, 0.24)
    inputs: list[str | Path] = ["-i", str(source)]
    next_input = 1
    overlay_entries: list[tuple[int, float, float]] = []
    for overlay in overlays:
        start = max(0.0, min(float(overlay.start), max(0.0, duration - 0.2)))
        end = min(duration - 0.05, max(start + 0.2, float(overlay.end)))
        if end <= start:
            continue
        inputs += ["-i", str(overlay.path)]
        overlay_entries.append((next_input, start, end))
        next_input += 1
    audio_input_index = 0
    if not has_audio:
        inputs += [
            "-f",
            "lavfi",
            "-t",
            f"{duration:.3f}",
            "-i",
            "anullsrc=channel_layout=stereo:sample_rate=48000",
        ]
        audio_input_index = next_input
        next_input += 1
    sfx_index: int | None = None
    if kill_sfx:
        inputs += ["-i", str(kill_sfx)]
        sfx_index = next_input
        next_input += 1

    video_filters = [
        (
            f"[0:v]scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
            f"fps={fps},setsar=1,format=yuv420p,"
            f"fade=t=in:st=0:d={fade_in:.3f},"
            f"fade=t=out:st={fade_out_start:.3f}:d={fade_out:.3f}[v0]"
        )
    ]
    current_video = "v0"
    for number, (overlay_index, overlay_start, overlay_end) in enumerate(
        overlay_entries, start=1
    ):
        video_filters.append(
            f"[{current_video}][{overlay_index}:v]overlay=0:0:eof_action=repeat:"
            f"enable='between(t,{overlay_start:.3f},{overlay_end:.3f})'[v{number}]"
        )
        current_video = f"v{number}"

    base_audio = (
        f"[{audio_input_index}:a]aresample=48000,"
        f"aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"afade=t=in:st=0:d={fade_in:.3f},"
        f"afade=t=out:st={fade_out_start:.3f}:d={fade_out:.3f}"
    )
    audio_filters: list[str] = []
    if sfx_index is not None:
        audio_filters.append(base_audio + "[game]")
        audio_filters.append(
            f"[{sfx_index}:a]aresample=48000,"
            "aformat=sample_fmts=fltp:channel_layouts=stereo,volume=0.8[sfx]"
        )
        audio_filters.append(
            "[game][sfx]amix=inputs=2:duration=first:dropout_transition=0:"
            "normalize=0,alimiter=limit=0.95[a]"
        )
    else:
        audio_filters.append(base_audio + "[a]")
    filter_complex = ";".join(video_filters + audio_filters)

    command: list[str | Path] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        f"[{current_video}]",
        "-map",
        "[a]",
        *encoder.codec_args,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-shortest",
        "-movflags",
        "+faststart",
        str(destination),
    ]
    run_quiet(command, env=toolchain.environment(), log_path=log_path)
    return destination


def render_title_clip(
    toolchain: Toolchain,
    image_path: str | Path,
    destination: str | Path,
    *,
    width: int,
    height: int,
    fps: int,
    duration: float,
    encoder: VideoEncoder | None = None,
    log_path: Path | None = None,
) -> Path:
    """Turn a still title card into a short clip with silent stereo audio."""
    ffmpeg, _ = toolchain.require_ffmpeg()
    encoder = encoder or choose_encoder(toolchain)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fade_in, fade_out_start, fade_out = _fade_pair(duration, 0.35, 0.35)
    command: list[str | Path] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-loop",
        "1",
        "-framerate",
        str(fps),
        "-t",
        f"{duration:.3f}",
        "-i",
        str(image_path),
        "-f",
        "lavfi",
        "-t",
        f"{duration:.3f}",
        "-i",
        "anullsrc=channel_layout=stereo:sample_rate=48000",
        "-filter_complex",
        (
            f"[0:v]scale={width}:{height},setsar=1,format=yuv420p,"
            f"fade=t=in:st=0:d={fade_in:.3f},"
            f"fade=t=out:st={fade_out_start:.3f}:d={fade_out:.3f}[v]"
        ),
        "-map",
        "[v]",
        "-map",
        "1:a",
        *encoder.codec_args,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-shortest",
        "-movflags",
        "+faststart",
        str(destination),
    ]
    run_quiet(command, env=toolchain.environment(), log_path=log_path)
    return destination


def _concat_line(path: Path) -> str:
    value = path.resolve().as_posix()
    value = value.replace("'", "'\\''")
    return f"file '{value}'"


def concat_segments(
    toolchain: Toolchain,
    segments: Sequence[Path],
    destination: str | Path,
    *,
    encoder: VideoEncoder | None = None,
    log_path: Path | None = None,
) -> Path:
    """Concatenate normalized MP4 segments without re-encoding."""
    ffmpeg, _ = toolchain.require_ffmpeg()
    encoder = encoder or choose_encoder(toolchain)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    list_path = destination.with_suffix(".concat.txt")
    list_path.write_text(
        "\n".join(_concat_line(Path(segment)) for segment in segments) + "\n",
        encoding="utf-8",
    )
    command: list[str | Path] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-fflags",
        "+genpts",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_path),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(destination),
    ]
    try:
        run_quiet(command, env=toolchain.environment(), log_path=log_path)
    except KillCutError:
        # Very occasionally two separately encoded clips disagree just enough
        # that stream-copy concatenation is rejected. Re-encode as a fallback.
        _concat_reencode(
            toolchain,
            segments,
            destination,
            encoder=encoder,
            log_path=log_path,
        )
    return destination


def _concat_reencode(
    toolchain: Toolchain,
    segments: Sequence[Path],
    destination: Path,
    *,
    encoder: VideoEncoder | None = None,
    log_path: Path | None = None,
) -> None:
    ffmpeg, _ = toolchain.require_ffmpeg()
    encoder = encoder or choose_encoder(toolchain)
    inputs: list[str | Path] = []
    for segment in segments:
        inputs += ["-i", str(segment)]
    streams = "".join(f"[{index}:v][{index}:a]" for index in range(len(segments)))
    filter_complex = f"{streams}concat=n={len(segments)}:v=1:a=1[v][a]"
    command: list[str | Path] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-map",
        "[a]",
        *encoder.codec_args,
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(destination),
    ]
    run_quiet(command, env=toolchain.environment(), log_path=log_path)


def mix_music(
    toolchain: Toolchain,
    video: str | Path,
    music: str | Path,
    destination: str | Path,
    *,
    duration: float,
    music_volume: float = 0.45,
    game_volume: float = 0.9,
    log_path: Path | None = None,
) -> Path:
    """Mix a looping background track under the game audio."""
    ffmpeg, _ = toolchain.require_ffmpeg()
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fade_out_duration = min(2.0, max(0.2, duration * 0.2))
    fade_out_start = max(0.0, duration - fade_out_duration)
    filter_complex = (
        "[0:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"volume={game_volume:.3f}[game];"
        "[1:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"volume={music_volume:.3f},atrim=duration={duration:.3f},"
        "asetpts=N/SR/TB,"
        f"afade=t=in:st=0:d={min(1.0, max(0.1, duration * 0.1)):.3f},"
        f"afade=t=out:st={fade_out_start:.3f}:d={fade_out_duration:.3f}[bgm];"
        "[game][bgm]amix=inputs=2:duration=first:dropout_transition=0:"
        "normalize=0[a]"
    )
    command: list[str | Path] = [
        ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-i",
        str(video),
        "-stream_loop",
        "-1",
        "-i",
        str(music),
        "-filter_complex",
        filter_complex,
        "-map",
        "0:v",
        "-map",
        "[a]",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(destination),
    ]
    run_quiet(command, env=toolchain.environment(), log_path=log_path)
    return destination
