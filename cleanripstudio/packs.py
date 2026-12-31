"""Every cover and disc of GameTDB for one console, from the packs that the site offers.

The packs are ZIP files, one for each language, with the games of both consoles. Only the parts
with the missing pictures are downloaded, and each picture is saved when it arrives, so a download
that was stopped goes on from there. GameTDB answers only so many requests of one computer, so
pictures that are close to each other come with one request, and the lists of files are kept. The packs have the fronts of the covers. The whole covers are only on the pages of
the games, so the program still gets those one by one.
"""

from __future__ import annotations

import http.client
import json
import re
import shutil
import struct
import zlib
from contextlib import closing
from dataclasses import astuple, dataclass
from pathlib import Path
from threading import Event
from typing import Iterator

from . import online
from .dump import DumpError, file_size, plural
from .merge import Cancelled, Progress

PAGE = "https://www.gametdb.com/Wii/Downloads"
PACK = "https://www.gametdb.com/download.php?FTP={name}"
CONSOLES = {"wii": "Wii", "gc": "GameCube"}
GAMECUBE = "DGPU"  # the first letters of the IDs of its discs
TAIL = 65557  # the longest end of a ZIP file, where its list of files is announced
SPAN, GAP = 64 * 1024**2, 2 * 1024**2  # one request, and what it may read for nothing
LARGEST = 20 * 1024**2  # no picture is near this
_NAME = re.compile(r"GameTDB-wii_(cover|disc)-([A-Z]{2})-[0-9-]+\.zip")
_FILE = re.compile(r"wii/(?:cover|disc)/[A-Z]{2}/([A-Z0-9]{6})\.png")


@dataclass
class Picture:
    game_id: str
    kind: str  # "cover" or "disc"
    language: str
    pack: str
    start: int  # in the pack, with its header
    end: int
    size: int
    crc: int

    @property
    def path(self) -> Path:
        return online.art_path(self.game_id, "front" if self.kind == "cover" else "disc")


@dataclass
class Plan:
    system: str
    pictures: list[Picture]  # those that are not on this computer

    @property
    def size(self) -> int:
        return sum(span[-1].end - span[0].start for span in _spans(self.pictures))

    def describe(self) -> str:
        if not self.pictures:
            return f"Every {CONSOLES[self.system]} cover and disc of GameTDB is here already."
        covers = sum(picture.kind == "cover" for picture in self.pictures)
        return (f"{plural(covers, 'cover')} and {plural(len(self.pictures) - covers, 'disc')} for "
                f"{CONSOLES[self.system]} are not here yet. The download is {file_size(self.size)}.")


#####################
# What the site has #
#####################

def _files(name: str, kind: str, language: str) -> list[Picture]:
    """The list of files at the end of a pack."""
    address = PACK.format(name=name)
    tail, total = online.get_tail(address, TAIL)
    end = tail.rfind(b"PK\5\6")
    if end < 0:
        raise ValueError("not a ZIP file")
    size, start = struct.unpack_from("<II", tail, end + 12)
    first = total - len(tail)
    listing = (tail[start - first:start - first + size] if start >= first
               else b"".join(online.read_range(address, start, start + size)))
    found, starts, at = [], [start], 0
    while listing[at:at + 4] == b"PK\1\2":
        crc, _packed, length, name_size, extra, comment = struct.unpack_from("<IIIHHH", listing,
                                                                             at + 16)
        offset, = struct.unpack_from("<I", listing, at + 42)
        text = listing[at + 46:at + 46 + name_size].decode("utf-8", "replace")
        at += 46 + name_size + extra + comment
        starts.append(offset)
        if match := _FILE.fullmatch(text):
            found.append(Picture(match[1], kind, language, name, offset, 0, length, crc))
    starts.sort()
    following = dict(zip(starts, starts[1:]))
    for picture in found:
        picture.end = following.get(picture.start, start)
    return [picture for picture in found if 0 < picture.end - picture.start < LARGEST]


def _saved_files(name: str, kind: str, language: str) -> list[Picture]:
    """A pack with the same name never changes, so its list is downloaded only once."""
    path = online.cache_dir() / "packs" / f"{name}.json"
    try:
        return [Picture(*values) for values in json.loads(path.read_text("utf-8"))]
    except (OSError, ValueError, TypeError):
        pass
    found = _files(name, kind, language)
    online._write(path, json.dumps([astuple(picture) for picture in found]).encode())
    return found


def _forget_old(names: dict[str, re.Match]) -> None:
    for path in (online.cache_dir() / "packs").glob("*.json"):
        if path.stem not in names:
            path.unlink(missing_ok=True)


def _rank(picture: Picture) -> tuple[int, str]:
    """The language that the program would choose for this game comes first."""
    order = online.languages(picture.game_id)
    language = picture.language
    return (order.index(language) if language in order else len(order)), language


def look(system: str, progress: Progress = lambda stage, value: None,
         cancel: Event | None = None) -> Plan:
    """Find the pictures that are missing here. Only the lists of the packs are read."""
    cancel = cancel or Event()
    try:
        page = online._get(PAGE, 30).decode("utf-8", "replace")
        names = {match[0]: match for match in _NAME.finditer(page)}
        if not names:
            raise ValueError("the packs are not on the page")
        _forget_old(names)
        best: dict[tuple[str, str], Picture] = {}
        for number, match in enumerate(names.values()):
            if cancel.is_set():
                raise Cancelled
            progress("packs", number / len(names))
            for picture in _saved_files(match[0], match[1], match[2]):
                if (picture.game_id[0] in GAMECUBE) != (system == "gc"):
                    continue
                key = picture.game_id, picture.kind
                if key not in best or _rank(picture) < _rank(best[key]):
                    best[key] = picture
    except online.Refused as error:
        raise DumpError(f"{error}. Try again later.") from error
    except (OSError, ValueError, struct.error, http.client.HTTPException) as error:
        raise DumpError(f"The packs of GameTDB could not be read: {error}") from error
    here = {path.stem for path in online.saved_art()}
    kinds = {"cover": online.COVER_KINDS, "disc": online.DISC_KINDS}
    return Plan(system, sorted(
        (picture for picture in best.values()
         if not any(f"{picture.game_id}-{kind}" in here for kind in kinds[picture.kind])),
        key=lambda picture: (picture.pack, picture.start)))


###############
# Downloading #
###############

def _spans(pictures: list[Picture]) -> list[list[Picture]]:
    """Pictures that are close to each other in a pack come with one request."""
    spans: list[list[Picture]] = []
    for picture in pictures:
        last = spans[-1] if spans else []
        if (last and last[0].pack == picture.pack and picture.start - last[-1].end <= GAP
                and picture.end - last[0].start <= SPAN):
            last.append(picture)
        else:
            spans.append([picture])
    return spans


def _unpack(data: bytes, picture: Picture) -> bytes:
    """One file of the ZIP. b"" if it is not the picture that the list announced."""
    if data[:4] != b"PK\3\4":
        return b""
    method, = struct.unpack_from("<H", data, 8)
    name_size, extra = struct.unpack_from("<HH", data, 26)
    body = data[30 + name_size + extra:]
    try:
        body = (body[:picture.size] if method == 0
                else zlib.decompressobj(-15).decompress(body, picture.size))
    except zlib.error:
        return b""
    good = (len(body) == picture.size and zlib.crc32(body) == picture.crc
            and body.startswith(b"\x89PNG"))
    return body if good else b""


def _read(span: list[Picture], cancel: Event) -> Iterator[tuple[Picture, bytes]]:
    """The data of each picture, as soon as it is here."""
    data, at = bytearray(), span[0].start
    address = PACK.format(name=span[0].pack)
    with closing(online.read_range(address, at, span[-1].end)) as pieces:
        for picture in span:
            while at + len(data) < picture.end:
                if cancel.is_set():
                    raise Cancelled
                if not (piece := next(pieces, b"")):
                    raise OSError("the download is not complete")
                data += piece
            yield picture, bytes(data[picture.start - at:picture.end - at])
            del data[:picture.end - at]
            at = picture.end


def download(plan: Plan, progress: Progress = lambda stage, value: None,
             cancel: Event | None = None) -> int:
    """Save the pictures. Return how many arrived."""
    cancel = cancel or Event()
    folder = online.cache_dir() / "art"
    saved, done, total = 0, 0, max(1, plan.size)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(folder).free < total * 1.1:
            raise DumpError(f"There is not enough free space for {file_size(total)}.")
        progress("pictures", 0)
    except OSError as error:
        raise DumpError(f"The pictures could not be saved: {error}") from error
    for span in _spans(plan.pictures):
        left, waits = span, [2, 6]
        while left:
            try:
                for picture, data in _read(left, cancel):
                    if body := _unpack(data, picture):
                        online._write(picture.path, body)
                        saved += 1
                    left = left[1:]
                    progress("pictures", (done + picture.end - span[0].start) / total)
            except (OSError, http.client.HTTPException) as error:
                if isinstance(error, online.Refused) or not waits:
                    raise DumpError(f"{error}. The {plural(saved, 'picture')} that arrived stay "
                                    "here. Try again later to get the others.") from error
                if cancel.wait(waits.pop(0)):
                    raise Cancelled from error
        done += span[-1].end - span[0].start
    progress("pictures", 1)
    return saved


def result(saved: int, plan: Plan) -> str:
    text = f"{plural(saved, 'picture')} saved."
    if missing := len(plan.pictures) - saved:
        text += f" {plural(missing, 'picture')} did not arrive correctly. You can try again."
    return text
