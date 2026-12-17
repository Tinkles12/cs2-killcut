from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .highlights import weapon_label
from .models import DemoData, Highlight, PlayerStat

DEFAULT_CLIP_OPTIONS = "NoHudDefault"


@dataclass(frozen=True)
class HighlightOptions:
    chain_gap: float = 8.0
    pre: float = 4.0
    post: float = 2.0
    min_kills: int = 1
    top: int = 12
    weapons: tuple[str, ...] = ()
    tickrate: float = 64.0

    def plan_dict(self) -> dict[str, Any]:
        return {
            "chain_gap_seconds": self.chain_gap,
            "pre_seconds": self.pre,
            "post_seconds": self.post,
            "min_kills": self.min_kills,
            "top": self.top,
            "weapons": list(self.weapons),
            "tickrate": self.tickrate,
        }


def build_plan(
    demo: DemoData,
    target: PlayerStat,
    highlights: Sequence[Highlight],
    options: HighlightOptions,
) -> dict[str, Any]:
    clip_dicts = [item.to_dict(index) for index, item in enumerate(highlights, start=1)]
    total_kills = sum(item.kill_count for item in highlights)
    total_seconds = sum(item.duration_seconds for item in highlights)
    return {
        "schema_version": 1,
        "tool": {"name": "cs2-killcut", "version": __version__},
        "demo": {
            "path": demo.path.as_posix(),
            "file_name": demo.path.name,
            "map_name": demo.map_name,
            "server_name": demo.server_name,
            "patch_version": demo.patch_version,
            "checksum": demo.checksum,
            "rounds": len(demo.rounds),
            "total_kills": demo.total_kills,
            "tickrate": demo.tickrate,
        },
        "target": target.to_dict(),
        "options": options.plan_dict(),
        "players": [player.to_dict() for player in demo.players],
        "highlights": clip_dicts,
        "totals": {
            "clips": len(highlights),
            "kills": total_kills,
            "duration_seconds": round(total_seconds, 3),
        },
    }


def parse_steamid(value: Any) -> int:
    """CSVG wants an integer SteamID64. Metadata only, so 0 is a safe fallback."""
    text = str(value or "").strip()
    if text.endswith(".0"):
        text = text[:-2]
    if text.isdigit():
        return int(text)
    return 0


def build_compilation(
    plan: dict[str, Any],
    *,
    output_directory: str | Path,
    base_file_name: str = "killcut_raw",
    fps: int = 60,
    width: int = 1920,
    height: int = 1080,
    clip_options: str = DEFAULT_CLIP_OPTIONS,
    playback_speed: float = 1.0,
) -> dict[str, Any]:
    """Build the compilation.json consumed by CS2 Video Generator."""
    demo = plan["demo"]
    target = plan["target"]
    steamid = parse_steamid(target.get("steamid"))
    checksum = demo.get("checksum") or "unknown"
    clips: list[dict[str, Any]] = []
    for item in plan["highlights"]:
        clip: dict[str, Any] = {
            "playerSteamId": steamid,
            "matchChecksum": checksum,
            "demoFilePath": demo["path"],
            "startTick": int(item["start_tick"]),
            "endTick": int(item["end_tick"]),
            "playerNameToSpectate": target["name"],
            "clipOptions": clip_options,
        }
        if float(playback_speed) != 1.0:
            clip["playbackSpeed"] = float(playback_speed)
        clips.append(clip)
    return {
        "settings": {
            "outputDirectory": str(Path(output_directory).resolve()).replace("\\", "/"),
            "baseFileName": base_file_name,
            "containerFormat": "mp4",
            "frameRate": int(fps),
            "width": int(width),
            "height": int(height),
            "fullscreen": False,
            "captureAudio": True,
            "concatenateClips": False,
            "deleteClipsAfterConcat": False,
        },
        "clips": clips,
    }


def describe_player(player: PlayerStat) -> str:
    steamid = f" ({player.steamid})" if player.steamid else ""
    return f"{player.name}{steamid}"


def weapons_summary(highlight: Highlight) -> str:
    return " + ".join(weapon_label(weapon) for weapon in highlight.weapons)
