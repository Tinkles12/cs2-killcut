from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .errors import KillCutError


def _exe_names(base: str) -> tuple[str, ...]:
    if os.name == "nt":
        return (f"{base}.exe",)
    return (base,)


def _project_roots() -> list[Path]:
    roots: list[Path] = []
    cwd = Path.cwd()
    roots.append(cwd)
    module = Path(__file__).resolve()
    for parent in module.parents:
        if (parent / "pyproject.toml").exists():
            roots.append(parent)
            break
    seen: set[Path] = set()
    unique: list[Path] = []
    for root in roots:
        if root not in seen:
            seen.add(root)
            unique.append(root)
    return unique


def _local_candidates(base: str) -> list[Path]:
    candidates: list[Path] = []
    for root in _project_roots():
        tools_dir = root / ".tools"
        if not tools_dir.exists():
            continue
        for name in _exe_names(base):
            candidates.extend(tools_dir.rglob(name))
    candidates = [path for path in candidates if path.is_file()]
    candidates.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return candidates


def _resolve_explicit(value: str, base: str) -> Path | None:
    path = Path(value).expanduser()
    if path.is_dir():
        direct = [path / name for name in _exe_names(base)]
        direct += [path / "bin" / name for name in _exe_names(base)]
        for candidate in direct:
            if candidate.is_file():
                return candidate
        for name in _exe_names(base):
            found = sorted(path.rglob(name))
            if found:
                return found[0]
        return None
    if path.is_file():
        return path.resolve()
    return None


def find_binary(base: str, explicit: str | None = None) -> Path | None:
    if explicit:
        resolved = _resolve_explicit(explicit, base)
        if resolved:
            return resolved
        raise KillCutError(f"Could not find {base} at {explicit}")
    env_value = os.environ.get(f"KILLCUT_{base.upper()}")
    if env_value:
        resolved = _resolve_explicit(env_value, base)
        if resolved:
            return resolved
        raise KillCutError(f"KILLCUT_{base.upper()} points to a missing {base}: {env_value}")
    local = _local_candidates(base)
    if local:
        return local[0].resolve()
    which = shutil.which(base)
    return Path(which).resolve() if which else None


@dataclass(frozen=True)
class Toolchain:
    csvg: Path | None
    ffmpeg: Path | None
    ffprobe: Path | None
    cs2_root: Path | None = None
    steam_dir: Path | None = None

    def require_ffmpeg(self) -> tuple[Path, Path]:
        if not self.ffmpeg:
            raise KillCutError(
                "FFmpeg was not found. Install it or run scripts/setup.ps1, "
                "then add its bin folder to PATH."
            )
        if not self.ffprobe:
            raise KillCutError(
                "ffprobe was not found next to FFmpeg. Install a full FFmpeg build."
            )
        return self.ffmpeg, self.ffprobe

    def require_csvg(self) -> Path:
        if not self.csvg:
            raise KillCutError(
                "CS2 Video Generator (csvg) was not found. Run scripts/setup.ps1 "
                "or install it from https://github.com/CS2OpenDev/CS2VideoGenerator."
            )
        return self.csvg

    def environment(self) -> dict[str, str]:
        env = os.environ.copy()
        if self.ffmpeg:
            env["PATH"] = str(self.ffmpeg.parent) + os.pathsep + env.get("PATH", "")
        env["PYTHONUTF8"] = "1"
        if self.steam_dir:
            env.setdefault(
                "Cs2VideoGenerator__SteamInstallationDirectory", str(self.steam_dir)
            )
        if self.cs2_root:
            env.setdefault(
                "Cs2VideoGenerator__Cs2RootInstallationDirectory", str(self.cs2_root)
            )
        # CSVG logs fatal errors through the .NET EventLog provider on Windows.
        # A normal desktop user can write there, but some restricted sessions
        # cannot and then the logging failure hides the useful error.
        env.setdefault("Logging__EventLog__LogLevel__Default", "None")
        return env


def discover_tools(
    *,
    csvg: str | None = None,
    ffmpeg: str | None = None,
    ffprobe: str | None = None,
    cs2_root: str | None = None,
    steam_dir: str | None = None,
) -> Toolchain:
    ffmpeg_path = find_binary("ffmpeg", ffmpeg)
    ffprobe_path = find_binary("ffprobe", ffprobe)
    if ffmpeg_path and not ffprobe_path:
        sibling = ffmpeg_path.with_name(
            "ffprobe.exe" if os.name == "nt" else "ffprobe"
        )
        if sibling.is_file():
            ffprobe_path = sibling
    csvg_path = find_binary("csvg", csvg)
    detected_steam, detected_cs2 = detect_steam_cs2()
    selected_steam = (
        Path(steam_dir).expanduser().resolve() if steam_dir else detected_steam
    )
    selected_cs2 = (
        Path(cs2_root).expanduser().resolve() if cs2_root else detected_cs2
    )
    if steam_dir and selected_steam and not selected_steam.exists():
        raise KillCutError(f"Steam folder not found: {selected_steam}")
    if cs2_root and selected_cs2 and not (selected_cs2 / "game" / "csgo").exists():
        raise KillCutError(f"CS2 folder looks wrong (missing game/csgo): {selected_cs2}")
    return Toolchain(
        csvg=csvg_path,
        ffmpeg=ffmpeg_path,
        ffprobe=ffprobe_path,
        cs2_root=selected_cs2,
        steam_dir=selected_steam,
    )


def _steam_library_paths(steam_dir: Path) -> list[Path]:
    paths = [steam_dir]
    vdf = steam_dir / "steamapps" / "libraryfolders.vdf"
    if not vdf.exists():
        return paths
    try:
        text = vdf.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return paths
    for raw in re.findall(r'"path"\s+"((?:[^"\\]|\\.)*)"', text):
        value = raw.replace("\\\\", "\\")
        candidate = Path(value)
        if candidate not in paths:
            paths.append(candidate)
    return paths


def detect_steam_cs2() -> tuple[Path | None, Path | None]:
    """Best-effort Steam/CS2 discovery on Windows, with a portable fallback."""
    steam_homes: list[Path] = []
    if os.name == "nt":
        try:
            import winreg

            for hive, key_name in (
                (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
            ):
                try:
                    with winreg.OpenKey(hive, key_name) as key:
                        value, _ = winreg.QueryValueEx(key, "SteamPath")
                    steam_homes.append(Path(value))
                except OSError:
                    continue
        except ImportError:
            pass
    for candidate in (
        Path(r"C:\Program Files (x86)\Steam"),
        Path(r"C:\Program Files\Steam"),
        Path(r"C:\Steam"),
        Path(r"D:\Steam"),
        Path(r"E:\Steam"),
    ):
        if candidate.exists() and candidate not in steam_homes:
            steam_homes.append(candidate)
    for steam_home in steam_homes:
        for library in _steam_library_paths(steam_home):
            root = library / "steamapps" / "common" / "Counter-Strike Global Offensive"
            if (root / "game" / "csgo").exists():
                return steam_home, root
    return (steam_homes[0] if steam_homes else None), None


def run_command(
    command: Sequence[str | Path],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    log_path: Path | None = None,
    echo: bool = True,
) -> int:
    """Run a command, stream its output, and write it to an optional UTF-8 log."""
    args = [str(item) for item in command]
    if echo:
        print("$", " ".join(args), flush=True)
    log_handle = None
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_handle = log_path.open("w", encoding="utf-8", errors="replace")
    try:
        process = subprocess.Popen(
            args,
            cwd=str(cwd) if cwd else None,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert process.stdout is not None
        for line in process.stdout:
            if echo:
                print(line, end="", flush=True)
            if log_handle:
                log_handle.write(line)
        return process.wait()
    except FileNotFoundError as exc:
        raise KillCutError(f"Could not start {args[0]}: {exc}") from exc
    finally:
        if log_handle:
            log_handle.close()


def run_capture(
    command: Sequence[str | Path],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> str:
    try:
        completed = subprocess.run(
            [str(item) for item in command],
            cwd=str(cwd) if cwd else None,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise KillCutError(f"Could not start {command[0]}: {exc}") from exc
    if completed.returncode != 0:
        raise KillCutError(
            f"Command failed ({completed.returncode}): {' '.join(map(str, command))}\n"
            f"{completed.stderr.strip()}"
        )
    return completed.stdout


def run_quiet(
    command: Sequence[str | Path],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    log_path: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a mostly quiet command and raise with its stderr on failure."""
    args = [str(item) for item in command]
    try:
        completed = subprocess.run(
            args,
            cwd=str(cwd) if cwd else None,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError as exc:
        raise KillCutError(f"Could not start {args[0]}: {exc}") from exc
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8", errors="replace") as handle:
            handle.write("$ " + " ".join(args) + "\n")
            if completed.stdout:
                handle.write(completed.stdout)
            if completed.stderr:
                handle.write(completed.stderr)
            handle.write(f"\n[exit {completed.returncode}]\n\n")
    if completed.returncode != 0:
        tail = (completed.stderr or completed.stdout or "").strip()[-6000:]
        raise KillCutError(
            f"Command failed ({completed.returncode}): {args[0]}\n{tail}"
        )
    return completed


def ffprobe_json(ffprobe: Path, path: Path) -> dict:
    output = run_capture(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=index,codec_type,codec_name,width,height,"
            "avg_frame_rate,sample_rate,channels",
            "-of",
            "json",
            str(path),
        ]
    )
    try:
        return json.loads(output)
    except json.JSONDecodeError as exc:
        raise KillCutError(f"ffprobe returned invalid JSON for {path}: {exc}") from exc
