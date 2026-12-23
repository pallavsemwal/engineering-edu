"""Where content comes from. Each source has a converter into the one format in format.py.

To add a source, write a function that takes the uploaded files and yields a Document for each
Concept and Problem, then add it to SOURCES. Everything after that is shared: checks, errors and
saving. Yield an Issue for anything that can't be converted. Never guess.
"""

import io
import lzma
import zipfile
import zlib
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import PurePosixPath
from typing import Any, Literal

from app.services.content.yaml_files import NotReadable, Path, read_yaml

MAX_FILES = 1_000
MAX_FILE_BYTES = 256 * 1024
MAX_IMAGE_BYTES = 500 * 1024
CONCEPT_FILE = "_concept.yaml"


@dataclass(frozen=True)
class Issue:
    """Something for the author to fix (error) or look at (warning)."""

    level: Literal["error", "warning"]
    message: str
    file: str | None = None
    field: str | None = None
    line: int | None = None


@dataclass(frozen=True)
class Document:
    """One Concept or Problem, as plain data in our format, not checked yet."""

    file: str
    kind: Literal["concept", "problem"]
    data: Any
    lines: Mapping[Path, int] = field(default_factory=dict)  # if the source has line numbers
    # Reads an image this names, or gives None if it isn't there.
    image: Callable[[str], bytes | None] = lambda name: None


class DamagedZip(Exception):
    pass


class Upload(Mapping[str, bytes]):
    """The files in an uploaded zip. Reads them only when asked, and never writes to disk."""

    def __init__(self, archive: bytes) -> None:
        try:
            self._zip = zipfile.ZipFile(io.BytesIO(archive))
        except zipfile.BadZipFile as error:
            raise DamagedZip from error
        self._entries = {
            name: entry
            for entry in self._zip.infolist()
            if not entry.is_dir() and _is_the_authors(name := entry.filename.replace("\\", "/"))
        }

    def __getitem__(self, name: str) -> bytes:
        limit = MAX_FILE_BYTES if name.endswith((".yaml", ".yml")) else MAX_IMAGE_BYTES
        try:
            with self._zip.open(self._entries[name]) as file:
                # Don't trust the size the zip claims: a tiny zip can unpack into gigabytes.
                data = file.read(limit + 1)
        except (
            *(zipfile.BadZipFile, zlib.error, lzma.LZMAError, EOFError, OSError),
            *(RuntimeError, NotImplementedError),  # encrypted, or an unusual compression
        ) as error:
            raise DamagedZip from error
        if len(data) > limit:
            raise NotReadable(f"This file is too large. The limit is {limit // 1024} KB.")
        return data

    def __iter__(self) -> Iterator[str]:
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)


def content_pack(files: Mapping[str, bytes]) -> Iterator[Document | Issue]:
    """The content team's YAML files. If there is a `content` folder, only that counts."""
    inside = [name for name in files if "content" in PurePosixPath(name).parts[:-1]]
    names = sorted(name for name in inside or files if name.endswith((".yaml", ".yml")))
    if not names:
        yield Issue("error", "No content files found. Zip the folder that holds the .yaml files.")
    if len(names) > MAX_FILES:
        yield Issue("error", f"Upload at most {MAX_FILES} content files at a time.")
        return
    for name in names:
        path = PurePosixPath(name)
        try:
            data, lines = read_yaml(files[name])
        except NotReadable as problem:
            yield Issue("error", problem.message, name, problem.field, problem.line)
            continue
        if path.name == CONCEPT_FILE:
            yield Document(name, "concept", data, lines)
            continue
        code = data.get("id")
        if isinstance(code, str) and path.name != f"{code}.yaml":
            message = f"The file name and id must match. Expected {code}.yaml."
            yield Issue("error", message, name, "id", lines[("id",)])
        yield Document(name, "problem", data, lines, partial(_beside, files, path))


def _beside(files: Mapping[str, bytes], path: PurePosixPath, image: str) -> bytes | None:
    return files.get(str(path.with_name(image)))


Converter = Callable[[Mapping[str, bytes]], Iterator[Document | Issue]]
SOURCES: dict[str, Converter] = {"content-pack": content_pack}


def _is_the_authors(name: str) -> bool:
    """Not one of the files that computers add, such as .DS_Store and __MACOSX."""
    return not any(part.startswith((".", "__MACOSX")) for part in name.split("/"))
