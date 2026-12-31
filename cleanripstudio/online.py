"""Redump lookup and GameTDB artwork."""

from __future__ import annotations

import http.client
import io
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .config import USER_AGENT, cache_dir
from .dump import DiscHeader

#############
# Addresses #
#############

# redump.org was replaced by redump.info in 2026.
DAT_URL = "https://redump.info/datfile/{system}"
SEARCH_URL = "https://redump.info/discs?q={sha1}"
ART_URL = "https://art.gametdb.com/wii/{kind}/{lang}/{game_id}.png"
# Best first. The "coverfull" kinds are the whole paper of the case: back, spine and front.
# Not "cover3D": those pictures have "USB Loader" written on the spine.
COVER_KINDS = ("coverfullHQ", "coverfull", "cover")
DISC_KINDS = ("disc",)
REPOSITORY = "Im-Monee/CleanRipStudio"
RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
HOME_PAGE = f"https://github.com/{REPOSITORY}"
RELEASE_PAGE = f"{HOME_PAGE}/releases/latest"
GUIDE_PAGE = f"{HOME_PAGE}/blob/main/docs/DETAILS.md"
ISSUES_PAGE = f"{HOME_PAGE}/issues"
DAT_MAX_AGE = 7 * 24 * 3600
_LANGS = {
    "E": ["US"], "N": ["US"], "J": ["JA"], "K": ["KO"], "Q": ["KO"], "T": ["KO"],
    "W": ["ZH"], "D": ["DE"], "F": ["FR"], "I": ["IT"], "S": ["ES"], "H": ["NL"],
    "R": ["RU"], "U": ["AU"],
}


#############
# Downloads #
#############

@dataclass
class RedumpResult:
    status: str  # "match", "no_match" or "unavailable"
    name: str = ""
    source: str = ""


def _get(url: str, timeout: float = 30) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _unpack(data: bytes) -> bytes:
    if data[:2] != b"PK":
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        name = next(n for n in archive.namelist() if n.lower().endswith(".dat"))
        return archive.read(name)


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(path)


##########
# Redump #
##########

_DAT_KEYS = {"crc32": "crc", "md5": "md5", "sha1": "sha1"}  # our names and theirs


def _search_dat(path: Path, hashes: dict[str, str]) -> str | None:
    """Return the game's name if one entry has every one of our hashes."""
    for game in ET.parse(path).getroot().iter("game"):
        for rom in game.iter("rom"):
            if all(rom.get(_DAT_KEYS[k], "").lower() == v for k, v in hashes.items()):
                return game.get("name", "")
    return None


def _dat_beside(folder: Path, system: str) -> Path | None:
    """CleanRip keeps its own Redump copy (wii.dat, gc.dat) on the SD card."""
    for parent in [folder, *list(folder.parents)[:3]]:
        for path in (parent / f"{system}.dat", parent / "cleanrip" / f"{system}.dat"):
            if path.is_file():
                return path
    return None


def _lists(system: str, dump_folder: Path, online: bool) -> list[tuple[Path, str]]:
    """The files with Redump's list for a console, and where each is from."""
    cached = cache_dir() / f"{system}.dat"
    fresh = cached.is_file() and time.time() - cached.stat().st_mtime < DAT_MAX_AGE
    if online and not fresh:
        try:
            data = _unpack(_get(DAT_URL.format(system=system)))
            if ET.fromstring(data).tag == "datafile":
                _write(cached, data)
                fresh = True
        except (OSError, ValueError, ET.ParseError, zipfile.BadZipFile, StopIteration,
                http.client.HTTPException):
            pass

    sources = [(cached, "redump.info" if fresh else "saved Redump list")]
    if beside := _dat_beside(dump_folder, system):
        sources.append((beside, "Redump list on the SD card"))
    return sources


def discs_of_size(size: int, system: str, dump_folder: Path, online: bool) -> list[dict[str, str]]:
    """The checksums of every disc in Redump with this size."""
    found = []
    for path, _source in _lists(system, dump_folder, online):
        try:
            roms = list(ET.parse(path).getroot().iter("rom"))
        except (OSError, ET.ParseError):
            continue
        for rom in roms:
            hashes = {ours: rom.get(theirs, "").lower() for ours, theirs in _DAT_KEYS.items()}
            if rom.get("size", str(size)) == str(size) and all(hashes.values()):
                found.append(hashes)
    return found


def check_redump(hashes: dict[str, str], system: str, dump_folder: Path,
                 online: bool = True) -> RedumpResult:
    """Look the finished ISO up in Redump's list for its console."""
    if system not in ("wii", "gc"):
        return RedumpResult("unavailable")
    checked = ""
    for path, source in _lists(system, dump_folder, online):
        try:
            name = _search_dat(path, hashes)
        except (OSError, ET.ParseError):
            continue
        if name is not None:
            return RedumpResult("match", name, source)
        checked = checked or source
    return RedumpResult("no_match", source=checked) if checked else RedumpResult("unavailable")


##########
# Covers #
##########

def find_art(header: DiscHeader, kinds: tuple[str, ...], online: bool = True,
             strict: bool = False) -> bytes:
    """Return the PNG of the first kind that exists, or b"".

    With strict, raise OSError if nothing was found because something went wrong.
    """
    failed = None
    for kind in kinds:
        try:
            if data := artwork(header, kind, online):
                return data
        except OSError as error:
            failed = error
    if strict and failed:
        raise failed
    return b""


def artwork(header: DiscHeader, kind: str, online: bool = True) -> bytes | None:
    """Return the PNG for one kind of picture, or None. OSError if that cannot be known."""
    game_id = header.game_id
    if len(game_id) != 6 or not (game_id.isascii() and game_id.isalnum()):
        return None
    cached = cache_dir() / "art" / f"{game_id}-{kind}.png"
    if cached.is_file():
        return cached.read_bytes()
    if not online:
        return None
    for lang in dict.fromkeys([*_LANGS.get(game_id[3], []), "EN", "US"]):
        try:
            data = _get(ART_URL.format(kind=kind, lang=lang, game_id=game_id), 15)
        except urllib.error.HTTPError as error:
            if error.code == 404:
                continue
            raise
        except (ValueError, http.client.HTTPException) as error:
            raise OSError(str(error)) from error
        if data.startswith(b"\x89PNG"):
            _write(cached, data)
            return data
    return None


def saved_art() -> list[Path]:
    """Every cover and disc that was downloaded."""
    return sorted((cache_dir() / "art").glob("*.png"))


def delete_art() -> None:
    """Delete them. A picture that is in use stays."""
    for path in saved_art():
        try:
            path.unlink()
        except OSError:
            pass


################
# New versions #
################

def _version(text: str) -> tuple[int, ...]:
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text)
    return tuple(map(int, match[1].split("."))) if match else ()


def newer_version() -> str:
    """The number of the latest release on GitHub if it is newer than this one, or ""."""
    try:
        tag = json.loads(_get(RELEASE_API, 10))["tag_name"]
        return tag.removeprefix("v") if _version(tag) > _version(__version__) else ""
    except (OSError, ValueError, KeyError, TypeError, AttributeError,
            http.client.HTTPException):
        return ""  # offline, or nothing is published: not worth a message
