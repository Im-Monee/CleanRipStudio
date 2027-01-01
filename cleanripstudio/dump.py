"""Find CleanRip dumps on disk and read what they say about themselves.

File layout, from the CleanRip 2.4.1 source:

* ``<name>.part0.iso``, ``<name>.part1.iso``...  raw pieces of the disc, in order.
  A disc that fits in one file is written as ``<name>.iso`` instead.
* ``<name>.bca``  64 bytes read from the disc's Burst Cutting Area. It is not
  part of the ISO, so it cannot be checked against it.
* ``<name>-dumpinfo.txt``  CRC32 of the whole disc, plus MD5 and SHA-1 when
  checksum calculation was enabled in CleanRip.

``<name>`` is the Redump name if CleanRip recognised the disc, otherwise the
game ID. Since 2.4.1 every dump has its own folder, ``cleanrip/dumps/<title>
[<id>]/``; older versions wrote everything to the root of the device.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Iterator

#################################
# Sizes, file names and regions #
#################################

SECTOR = 2048
DISC_SIZES = {
    0x0AE0B0 * SECTOR: "GameCube / mini disc",
    0x230480 * SECTOR: "Wii single layer",
    0x3F69C0 * SECTOR: "Wii dual layer",
}
BCA_SIZE = 64
SCAN_DEPTH = 4

_PART = re.compile(r"^(?P<name>.+)\.part(?P<num>\d+)\.iso$", re.I)
_ISO = re.compile(r"^(?P<name>.+)\.iso$", re.I)
_INFO_SUFFIX = "-dumpinfo.txt"
_REGIONS = {
    "E": "USA", "N": "USA", "J": "Japan", "K": "Korea", "Q": "Korea",
    "T": "Korea", "W": "Taiwan", "D": "Germany", "F": "France", "I": "Italy",
    "S": "Spain", "H": "Netherlands", "R": "Russia", "U": "Australia",
    "P": "Europe", "X": "Europe", "Y": "Europe", "Z": "Europe",
    "L": "Europe", "M": "Europe",
}


##########################
# What a dump is made of #
##########################

class DumpError(Exception):
    """A problem to show to the user as it is."""


@dataclass
class DiscHeader:
    game_id: str = ""
    title: str = ""
    system: str = ""  # "wii", "gc" or "" when unknown
    disc_number: int = 1
    version: int = 0  # of the disc: 1 is "Rev 1"

    @property
    def region(self) -> str:
        return _REGIONS.get(self.game_id[3:4], "Unknown")

    @property
    def system_name(self) -> str:
        return {"wii": "Wii", "gc": "GameCube"}.get(self.system, "Unknown")


@dataclass
class DumpInfo:
    path: Path
    internal_name: str = ""
    crc32: str = ""
    md5: str = ""
    sha1: str = ""
    cleanrip_version: str = ""
    verified_by_cleanrip: bool | None = None

    @property
    def hashes(self) -> dict[str, str]:
        found = {"crc32": self.crc32, "md5": self.md5, "sha1": self.sha1}
        return {k: v for k, v in found.items() if v}


@dataclass
class Dump:
    name: str
    parts: list[Path]
    info: DumpInfo | None = None
    bca: Path | None = None
    header: DiscHeader = field(default_factory=DiscHeader)
    parts_deleted: bool = False  # set by merge.delete_parts
    check_only: bool = False  # a finished ISO: it is read, and nothing is written
    kind: str = "ISO"  # or another format of library.FORMATS, which can only be checked
    iso_name: str = ""  # set by batch.plan when two games would get the same file name

    @property
    def folder(self) -> Path:
        return self.parts[0].parent

    @cached_property
    def part_sizes(self) -> list[int]:
        """Read once, so the dump can still be shown if the SD card is removed."""
        return [p.stat().st_size for p in self.parts]

    @cached_property
    def bca_size(self) -> int:
        return self.bca.stat().st_size if self.bca else 0

    @property
    def size(self) -> int:
        return sum(self.part_sizes)

    @property
    def title(self) -> str:
        """The simple name, used for display and for the final ISO."""
        if self.check_only:
            return self.name
        return simple_name(self.full_name) or self.header.game_id or self.name

    @property
    def full_name(self) -> str:
        if not _is_id_name(self.name, self.header.game_id):
            return self.name
        # The disc was not in CleanRip's database. The folder has the title.
        folder = re.sub(r"\s*\(\d{4}-\d\d-\d\d_[\d-]+\)$", "", self.folder.name)
        match = re.match(r"^(.+?) \[[^\]]+\]$", folder)
        internal = self.info.internal_name if self.info else ""
        title = (match.group(1) if match else "") or internal or self.header.title
        if title and self.header.disc_number > 1:
            title += f" (Disc {self.header.disc_number})"
        return title or self.name

    def problems(self) -> tuple[list[str], list[str]]:
        """Return (errors that block the merge, warnings)."""
        errors, warnings = [], []
        if self.check_only:
            if not self.header.system:
                errors.append("This file is not a Wii or GameCube ISO.")
            elif self.kind == "ISO" and self.size not in DISC_SIZES:
                warnings.append("This ISO does not have the size of a complete disc, so it "
                                "cannot match Redump.")
            return errors, warnings
        numbers = [part_number(p) for p in self.parts]
        if len(set(self.parts)) != len(self.parts):
            errors.append("The same part was selected twice.")
        if None not in numbers and numbers != list(range(len(numbers))):
            missing = sorted(set(range(max(numbers) + 1)) - set(numbers))
            if missing:
                names = ", ".join(f"part{n}" for n in missing)
                errors.append(f"Missing file: {names}.")
            else:
                errors.append("The parts are not in order (part0, part1, ...).")
        if 0 in self.part_sizes:
            errors.append("One of the parts is empty.")
        if not self.header.system:
            warnings.append("The first file does not start like a Wii or GameCube disc.")
        if self.size not in DISC_SIZES:
            warnings.append(
                "The total size does not match a Wii or GameCube disc. "
                "The last part may be missing or incomplete."
            )
        if self.info is None:
            warnings.append("No -dumpinfo.txt found: the ISO cannot be compared with the dump.")
        elif not self.info.hashes:
            warnings.append("The -dumpinfo.txt file has no checksums.")
        elif not self.info.sha1:
            warnings.append(
                "CleanRip saved only the CRC32: checksum calculation was off during the dump."
            )
        if self.bca is None:
            warnings.append("No .bca file found. It is not needed to build the ISO.")
        elif self.bca_size != BCA_SIZE:
            warnings.append("The .bca file is not 64 bytes long, so it may be damaged.")
        return errors, warnings


#########
# Names #
#########

def plural(count: int, word: str) -> str:
    """'1 game', '2 games'."""
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def gigabytes(size: int) -> str:
    """'4.37 GB', the same number that Windows shows: 1024-based and cut, not rounded."""
    return f"{size * 100 // 1024**3 / 100:.2f} GB"


def file_size(size: int) -> str:
    """'812 bytes', '2.6 KB', '14.0 MB': in the unit that fits."""
    if size < 1024:
        return plural(size, "byte")
    value = size / 1024
    for unit in ("KB", "MB", "GB"):
        if value < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def part_number(path: Path) -> int | None:
    match = _PART.match(path.name)
    return int(match["num"]) if match else None


def _is_id_name(name: str, game_id: str) -> bool:
    if game_id and name.upper().startswith(game_id.upper()):
        return True
    return bool(re.fullmatch(r"[A-Z0-9]{6}(-disc\d+)?|disc\d+", name))


def simple_name(full_name: str) -> str:
    """'Super Mario Galaxy 2 (Europe) (En,Fr)' -> 'Super Mario Galaxy 2'.

    The disc number is kept: without it the discs of one game would all get
    the same file name.
    """
    disc = re.search(r"\((Disc [^)]+)\)", full_name, re.I)
    name = re.sub(r"\s*[(\[][^)\]]*[)\]]", "", full_name)
    if disc:
        name = f"{name} ({disc.group(1)})"
    return safe_name(name)


def safe_name(name: str) -> str:
    """Leave out what a file name cannot have."""
    name = re.sub(r"\s*:\s*", " - ", name)
    name = re.sub(r'[<>"/\\|?*\x00-\x1f]', "", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)", name, re.I):
        name += "_"
    return name


#####################
# Reading the files #
#####################

def read_header(path: Path, offset: int = 0) -> DiscHeader:
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read(0x60)
    if len(data) < 0x60:
        return DiscHeader()
    if data[0x18:0x1C] == b"\x5d\x1c\x9e\xa3":
        system = "wii"
    elif data[0x1C:0x20] == b"\xc2\x33\x9f\x3d":
        system = "gc"
    else:
        return DiscHeader()
    title = data[0x20:0x60].split(b"\0")[0]
    encoding = "shift_jis" if data[3:4] == b"J" else "latin-1"
    return DiscHeader(
        game_id=data[:6].decode("ascii", "replace"),
        title=title.decode(encoding, "replace").strip(),
        system=system,
        disc_number=data[6] + 1,
        version=data[7],
    )


def read_info(path: Path) -> DumpInfo:
    text = path.read_bytes().decode("utf-8", "replace")
    info = DumpInfo(path)

    def grab(pattern: str) -> str:
        match = re.search(pattern, text, re.I | re.M)
        return match.group(1).strip() if match else ""

    info.cleanrip_version = grab(r"CleanRip v([\d.]+)")
    info.internal_name = grab(r"^Internal Name:[ \t]*(.*)$")
    info.crc32 = grab(r"^CRC32:\s*([0-9a-f]{8})\b").lower()
    info.md5 = grab(r"^MD5:\s*([0-9a-f]{32})\b").lower()
    info.sha1 = grab(r"^SHA-?1:\s*([0-9a-f]{40})\b").lower()
    verified = grab(r"^Verified:\s*(yes|no)\b").lower()
    info.verified_by_cleanrip = {"yes": True, "no": False}.get(verified)
    return info


#####################
# Searching folders #
#####################

def _find(folder: Path, name: str, suffix: str, dumps_in_folder: int) -> Path | None:
    """Find a companion file.

    With checksums off CleanRip can rename the parts but not the dumpinfo, so
    a single companion in a folder with a single dump is accepted too.
    """
    files = [p for p in folder.iterdir()
             if p.is_file() and p.name.lower().endswith(suffix)]
    for path in files:
        if path.name[: -len(suffix)].lower() == name.lower():
            return path
    return files[0] if len(files) == 1 and dumps_in_folder == 1 else None


def _build(name: str, parts: list[Path], dumps_in_folder: int) -> Dump:
    folder = parts[0].parent
    info = _find(folder, name, _INFO_SUFFIX, dumps_in_folder)
    dump = Dump(
        name=name,
        parts=parts,
        info=read_info(info) if info else None,
        bca=_find(folder, name, ".bca", dumps_in_folder),
        header=read_header(parts[0]),
    )
    dump.part_sizes, dump.bca_size  # noqa: B018  (fill the cache now)
    return dump


def _dumps_in(folder: Path) -> dict[str, list[Path]]:
    groups: dict[str, list[Path]] = {}
    singles = []
    for path in sorted(folder.iterdir()):
        if path.name.startswith(".") or not path.is_file():
            continue
        if match := _PART.match(path.name):
            groups.setdefault(match["name"], []).append(path)
        elif match := _ISO.match(path.name):
            singles.append((match["name"], path))
    for paths in groups.values():
        paths.sort(key=part_number)
    # A plain .iso is a dump only if CleanRip left a dumpinfo for it.
    for name, path in singles:
        if name not in groups and (folder / (name + _INFO_SUFFIX)).is_file():
            groups[name] = [path]
    return groups


def _folders(root: Path) -> Iterator[Path]:
    """The folder and those inside it, without unfinished dumps."""
    if not root.is_dir():
        raise DumpError(f"Folder not found: {root}")
    for current, dirs, _files in os.walk(root):
        folder = Path(current)
        depth = len(folder.relative_to(root).parts)
        dirs[:] = sorted(d for d in dirs if not d.startswith(".")
                         and not d.endswith("(incomplete)")) if depth < SCAN_DEPTH else []
        yield folder


def scan(root: Path) -> list[Dump]:
    """Find every finished dump in a folder: one dump, 'cleanrip', or the whole SD."""
    found, problem = [], None
    for folder in _folders(Path(root)):
        try:
            groups = _dumps_in(folder)
        except OSError as error:
            problem = error
            continue
        for name, parts in groups.items():
            try:
                found.append(_build(name, parts, len(groups)))
            except OSError as error:  # it does not hide the others
                problem = error
    if problem and not found and not isinstance(problem, PermissionError):
        raise DumpError(f"Cannot read {root}: {problem.strerror or problem}") from problem
    return sorted(found, key=lambda d: d.title.lower())


def from_parts(paths: list[Path]) -> Dump:
    """Build a dump from files picked by hand, kept in the order given."""
    paths = [Path(p) for p in paths]
    if not paths:
        raise DumpError("No files selected.")
    for path in paths:
        if not path.is_file():
            raise DumpError(f"File not found: {path}")
    match = _PART.match(paths[0].name) or _ISO.match(paths[0].name)
    name = match["name"] if match else paths[0].stem
    try:
        return _build(name, paths, max(1, len(_dumps_in(paths[0].parent))))
    except OSError as error:
        raise DumpError(f"Cannot read {paths[0]}: {error.strerror or error}") from error


def from_iso(path: Path) -> Dump:
    """A finished ISO, only to be checked."""
    path = Path(path)
    if part_number(path) is not None:
        raise DumpError(f"{path.name} is only one part of a dump. "
                        "Open its folder as a CleanRip folder instead.")
    try:
        dump = Dump(name=path.stem, parts=[path], header=read_header(path), check_only=True)
        dump.part_sizes  # noqa: B018  (fill the cache now)
    except OSError as error:
        raise DumpError(f"Cannot read {path}: {error.strerror or error}") from error
    return dump


def scan_isos(root: Path) -> list[Dump]:
    """Find every finished ISO in a folder."""
    found = []
    for folder in _folders(Path(root)):
        try:
            paths = list(folder.iterdir())
        except OSError:
            continue
        for path in paths:
            if (_ISO.match(path.name) and not path.name.startswith(".")
                    and ".partial." not in path.name and part_number(path) is None
                    and path.is_file()):
                found.append(from_iso(path))
    return sorted(found, key=lambda d: d.title.lower())
