#!/usr/bin/env python3
"""Download and unpack the Windows capture/encoding tools used by KillCut.

This intentionally uses only the Python standard library so it can run before
the project package (and its compiled demo parser) is installed.
"""

from __future__ import annotations

import argparse
import os
import pathlib
import sys
import time
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOLS = ROOT / ".tools"

CSVG_VERSION = "0.10.1"
CSVG_URL = (
    "https://github.com/CS2OpenDev/CS2VideoGenerator/releases/download/"
    f"v{CSVG_VERSION}/csvg-{CSVG_VERSION}-win-x64.zip"
)
CSVG_DIR = TOOLS / "csvg"
CSVG_ZIP = CSVG_DIR / f"csvg-{CSVG_VERSION}-win-x64.zip"

FFMPEG_URL = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
    "ffmpeg-master-latest-win64-gpl-shared.zip"
)
FFMPEG_DIR = TOOLS / "ffmpeg"
FFMPEG_ZIP = FFMPEG_DIR / "ffmpeg-master-latest-win64-gpl-shared.zip"

CHUNK_SIZE = 4 * 1024 * 1024


def _open(url: str, byte_range: tuple[int, int] | None = None, timeout: int = 120):
    headers = {"User-Agent": "cs2-killcut-setup"}
    if byte_range is not None:
        headers["Range"] = f"bytes={byte_range[0]}-{byte_range[1]}"
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=timeout)


def total_size(url: str, attempts: int = 8) -> int:
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            with _open(url, (0, 0), timeout=60) as response:
                content_range = response.headers.get("Content-Range", "")
                if "/" in content_range:
                    return int(content_range.rsplit("/", 1)[1])
                length = response.headers.get("Content-Length")
                if length:
                    return int(length)
                raise RuntimeError("Server did not report the download size.")
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            print(f"  size probe attempt {attempt} failed: {exc}", flush=True)
            time.sleep(2)
    raise RuntimeError(f"Could not read download size for {url}: {last_error}")


def download(url: str, destination: pathlib.Path, attempts: int = 8) -> int:
    destination.parent.mkdir(parents=True, exist_ok=True)
    total = total_size(url)
    have = destination.stat().st_size if destination.exists() else 0
    if have > total:
        destination.unlink()
        have = 0
    print(f"  downloading {destination.name}: {have}/{total} bytes", flush=True)
    while have < total:
        end = min(total - 1, have + CHUNK_SIZE - 1)
        try:
            with _open(url, (have, end), timeout=120) as response:
                if response.status != 206:
                    if have == 0 and response.status == 200:
                        data = response.read()
                    else:
                        raise RuntimeError(
                            f"Expected HTTP 206 for range {have}-{end}, got {response.status}"
                        )
                else:
                    data = response.read()
            if not data:
                raise RuntimeError("Empty chunk")
            with destination.open("ab") as handle:
                handle.write(data)
            have += len(data)
            print(
                f"\r  {destination.name}: {have}/{total} "
                f"({have / total * 100:.1f}%)",
                end="",
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"\n  chunk at {have} failed: {exc}", flush=True)
            attempts -= 1
            if attempts <= 0:
                raise
            time.sleep(3)
    print()
    return have


def verify_zip(path: pathlib.Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            bad = archive.testzip()
            if bad:
                raise RuntimeError(f"CRC check failed for {bad}")
    except Exception:
        path.unlink(missing_ok=True)
        raise


def extract(path: pathlib.Path, destination: pathlib.Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    # The release archives are trusted, but reject entries that would escape the
    # destination anyway.
    with zipfile.ZipFile(path) as archive:
        root = destination.resolve()
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if root not in target.parents and target != root:
                raise RuntimeError(f"Unsafe archive path: {member.filename}")
        archive.extractall(destination)


def find_exe(directory: pathlib.Path, name: str) -> pathlib.Path | None:
    if os.name == "nt":
        name = name if name.lower().endswith(".exe") else name + ".exe"
    found = sorted(directory.rglob(name))
    return found[0] if found else None


def install_csvg(force: bool = False) -> pathlib.Path:
    existing = find_exe(CSVG_DIR, "csvg.exe")
    if existing and not force:
        print(f"CSVG already present: {existing}")
        return existing
    print(f"Installing CS2 Video Generator v{CSVG_VERSION}...")
    if force:
        CSVG_ZIP.unlink(missing_ok=True)
    # download() resumes an existing partial file and is a no-op once the
    # archive has reached its reported size.
    download(CSVG_URL, CSVG_ZIP)
    verify_zip(CSVG_ZIP)
    extract(CSVG_ZIP, CSVG_DIR)
    found = find_exe(CSVG_DIR, "csvg.exe")
    if not found:
        raise RuntimeError("CSVG archive did not contain csvg.exe")
    print(f"Installed CSVG: {found}")
    return found


def install_ffmpeg(force: bool = False) -> pathlib.Path:
    existing = find_exe(FFMPEG_DIR, "ffmpeg.exe")
    if existing and not force:
        print(f"FFmpeg already present: {existing}")
        return existing
    print("Installing a portable FFmpeg build (BtbN GPL shared)...")
    if force:
        FFMPEG_ZIP.unlink(missing_ok=True)
    download(FFMPEG_URL, FFMPEG_ZIP)
    verify_zip(FFMPEG_ZIP)
    extract(FFMPEG_ZIP, FFMPEG_DIR)
    found = find_exe(FFMPEG_DIR, "ffmpeg.exe")
    if not found:
        raise RuntimeError("FFmpeg archive did not contain ffmpeg.exe")
    print(f"Installed FFmpeg: {found}")
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only",
        choices=["all", "csvg", "ffmpeg"],
        default="all",
        help="Install only one of the tools (default: all).",
    )
    parser.add_argument("--force", action="store_true", help="Redownload and re-extract.")
    args = parser.parse_args()
    if os.name != "nt":
        print("This bootstrap script targets Windows (the CSVG archive is win-x64).")
        return 1
    TOOLS.mkdir(parents=True, exist_ok=True)
    if args.only in {"all", "csvg"}:
        install_csvg(force=args.force)
    if args.only in {"all", "ffmpeg"}:
        install_ffmpeg(force=args.force)
    print("\nTools are ready. Run: .venv\\Scripts\\killcut.exe doctor")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
