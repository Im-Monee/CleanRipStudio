"""Write a smaller copy of a checked ISO: WBFS for USB loaders, RVZ for Dolphin.

The work is done by nodtool (https://github.com/encounter/nod, MIT or Apache 2.0).
It is not part of this program: it is downloaded once, when the user agrees, and
it runs only if it is exactly the file named here.
"""

from __future__ import annotations

import ctypes
import hashlib
import http.client
import platform
import re
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from .config import cache_dir
from . import dump as dumps
from .dump import DumpError, read_header
from .merge import Cancelled, HashMismatch, Progress, Result, check_folder, file_stamp
from .online import _get, _write
from .records import Record, remember

################################################################
# Formats, and the program that writes them                    #
# The SHA-256 of each file is fixed: nothing else is ever run. #
################################################################

FORMATS = {"wbfs": "WBFS, for USB loaders on the Wii", "rvz": "RVZ, for the Dolphin emulator"}
NOTES = {"iso": "An exact copy of the disc and the largest format.",
         "wbfs": "Smaller than an ISO. GameCube games do not use it, so they stay ISO.",
         "rvz": "The smallest format. Nothing is lost: it can become the same ISO again."}
TOOL_PAGE = "https://github.com/encounter/nod"
TOOL_VERSION = "2.0.0-alpha.12"
TOOL_URL = f"{TOOL_PAGE}/releases/download/v{TOOL_VERSION}/{{name}}"
TOOLS = {  # system and processor: file, SHA-256
    ("win32", "amd64"): ("nodtool-windows-x86_64.exe",
                         "f65de62c44f0ad5d179eff85bd1e92099713ffacbf717f651fb761129a25c7bc"),
    ("win32", "arm64"): ("nodtool-windows-arm64.exe",
                         "463d5f7fd7d753fde05c6772f8114ec6f8ab6eaf054790ed9b95a89ef8c63526"),
    ("win32", "x86"): ("nodtool-windows-x86.exe",
                       "293ad6cb4eed336c65e154878106a8edcc920905cb667e5d04a7baa4c3d65621"),
    ("linux", "x86_64"): ("nodtool-linux-x86_64",
                          "ee8345c004248eb82a86dd0c6068e0fcf3dc75baf68d18fe949bf4589822f5a5"),
    ("linux", "aarch64"): ("nodtool-linux-aarch64",
                           "33e801c0e4aee7e714ad84e89521f50e2f79005571b9d4779b695e44ea21ff99"),
    ("linux", "i686"): ("nodtool-linux-i686",
                        "efaa034f4d32a14856d5150c7eee45876ec38c07f75572cb6b4c33423c5850ce"),
}
TOOL_QUESTION = (f"This needs nodtool {TOOL_VERSION}, a free program by other people "
                 f"({TOOL_PAGE}).\n\nDownload it now? It is about 3.5 MB, and you need "
                 "it only once.")


######################
# Results and errors #
######################

class ToolError(DumpError):
    """nodtool stopped with an error."""


@dataclass
class Export:
    path: Path
    size: int
    iso_size: int


###################
# Getting nodtool #
###################

def _tool() -> tuple[str, str]:
    try:
        return TOOLS[sys.platform, platform.machine().lower()]
    except KeyError:
        raise DumpError("Exporting is not available for this type of computer.") from None


def tool_path() -> Path:
    return cache_dir() / "tools" / TOOL_VERSION / _tool()[0]


def tool_ready() -> bool:
    try:
        return hashlib.sha256(tool_path().read_bytes()).hexdigest() == _tool()[1]
    except OSError:
        return False


_lock = threading.Lock()


def download_tool() -> None:
    with _lock:  # two jobs can need it at the same time
        if not tool_ready():
            _download_tool()


def _download_tool() -> None:
    name, expected = _tool()
    try:
        data = _get(TOOL_URL.format(name=name), 60)
        if hashlib.sha256(data).hexdigest() != expected:
            raise DumpError("The nodtool download is not the expected file, so it was not saved.")
        _write(tool_path(), data)
        tool_path().chmod(0o755)
    except (OSError, http.client.HTTPException) as error:
        raise DumpError(f"nodtool could not be downloaded: {error}") from error


#########################
# What nodtool can take #
#########################

def formats_for(iso: Path) -> list[str]:
    """GameCube loaders do not use WBFS."""
    return ["wbfs", "rvz"] if read_header(iso).system == "wii" else ["rvz"]


def stray_part(iso: Path) -> str:
    """The name of a file beside a whole ISO that nodtool would take for the rest of it."""
    for extra in (iso.with_name(f"{iso.stem}.part1.iso"), iso.with_name(f"{iso.name}.1")):
        if extra.exists():
            return extra.name
    return ""


def stray_message(name: str) -> str:
    return (f"nodtool would mix the ISO with {name}, which is in the same folder. "
            "Move the ISO to another folder, then check it again.")


###################
# Running nodtool #
###################

def _bytes_read(process: subprocess.Popen) -> int:
    """How much a running program has read so far, or 0 if the system does not say."""
    if sys.platform == "win32":
        counters = (ctypes.c_ulonglong * 6)()
        ctypes.windll.kernel32.GetProcessIoCounters(
            ctypes.c_void_p(int(process._handle)), counters)
        return counters[3]
    try:
        text = Path(f"/proc/{process.pid}/io").read_text()
        return int(re.search(r"rchar: (\d+)", text)[1])
    except (OSError, TypeError):
        return 0


def run_tool(args: list[str], stage: str, size: int, progress: Progress, cancel: Event) -> str:
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    progress(stage, 0)
    # What it prints is short, so the pipe cannot fill up while it runs.
    process = subprocess.Popen(
        [str(tool_path()), "--no-color", *args], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=flags)
    try:
        while True:
            try:
                output = process.communicate(timeout=0.2)[0].decode("utf-8", "replace")
                break
            except subprocess.TimeoutExpired:
                if cancel.is_set():
                    raise Cancelled from None
                progress(stage, min(_bytes_read(process) / size, 0.99))
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
    if cancel.is_set():
        raise Cancelled
    if process.returncode:
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        raise ToolError(f"nodtool failed: {lines[-1] if lines else process.returncode}")
    progress(stage, 1)
    return output


def _hashes(output: str) -> dict[str, str]:
    names = {"CRC32": "crc32", "SHA-1": "sha1"}
    return {names[name]: value for name, value in
            re.findall(r"^(CRC32|SHA-1)\s*: ([0-9a-f]+)", output, re.M)}


########################################
# Reading and writing compressed games #
########################################

def hash_image(path: Path, size: int, progress: Progress, cancel: Event) -> dict[str, str]:
    """CRC32 and SHA-1 of the whole disc in a compressed file."""
    if not tool_ready():
        raise DumpError("nodtool is missing. Download it first.")
    found = _hashes(run_tool(["verify", str(path.resolve())], "verify", size, progress, cancel))
    if set(found) != {"crc32", "sha1"}:
        raise DumpError("nodtool gave an answer that this program does not understand.")
    return found


def export(result: Result, target: Path, progress: Progress = lambda stage, value: None,
           cancel: Event | None = None, overwrite: bool = False) -> Export:
    """Write the copy, then read the whole game back from it and compare.

    result is the check of the ISO, which is only ever read.
    """
    cancel, iso, target = cancel or Event(), result.iso, Path(target)
    kind = target.suffix.lower()[1:]
    temp = target.with_name(f"{target.stem}.partial.{kind}")
    try:
        if not iso.is_file() or file_stamp(iso) != result.stamp:
            raise DumpError("The ISO was moved or changed after the check. Check it again.")
        size = result.stamp[0]
        if size not in dumps.DISC_SIZES:
            raise DumpError("Only the ISO of a complete disc can be exported.")
        if kind not in formats_for(iso):
            raise DumpError("Wii games can be exported to .wbfs or .rvz, and GameCube games to .rvz.")
        if name := stray_part(iso):
            raise DumpError(stray_message(name))
        if target.exists() and not overwrite:
            raise DumpError(f"{target.name} already exists.")
        check_folder(target.parent, size)
        if not tool_ready():
            raise DumpError("nodtool is missing. Download it first.")
        run_tool(["convert", str(iso.resolve()), str(temp.resolve())], "export", size,
                  progress, cancel)
        size_now = temp.stat().st_size
        found = _hashes(run_tool(["verify", str(temp.resolve())], "verify", size_now,
                                  progress, cancel))
        if found != {k: result.hashes[k] for k in ("crc32", "sha1")}:
            raise HashMismatch("The copy does not hold the same game, so it was deleted. "
                               "The ISO was not changed.")
        temp.replace(target)
        remember(file_stamp(target), read_header(iso).game_id,
                 Record(found, result.redump.status, result.redump.name))
        return Export(target, size_now, size)
    except OSError as error:
        raise DumpError(f"Read or write error: {error.strerror or error}") from error
    finally:
        temp.unlink(missing_ok=True)
