"""The images in a Problem: where they are, and whether each file is safe to show."""

import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any
from xml.parsers import expat

from app.core.storage import links_to
from app.services.content.yaml_files import NotReadable, Path

MAX_WIDTH = 1600  # pixels, for PNG and JPG. An SVG has no size of its own

SVG = "http://www.w3.org/2000/svg"
XML = "http://www.w3.org/XML/1998/namespace"
HREFS = {"href", "http://www.w3.org/1999/xlink href"}
# Everything a still drawing needs. Anything else is refused, so a new trick is too.
ELEMENTS = {
    "svg",
    "g",
    "defs",
    "symbol",
    "use",
    "title",
    "desc",
    "metadata",
    "style",
    "switch",
    "view",
    "path",
    "rect",
    "circle",
    "ellipse",
    "line",
    "polyline",
    "polygon",
    "text",
    "tspan",
    "textPath",
    "marker",
    "clipPath",
    "mask",
    "pattern",
    "linearGradient",
    "radialGradient",
    "stop",
    "filter",
    "feBlend",
    "feColorMatrix",
    "feComponentTransfer",
    "feComposite",
    "feConvolveMatrix",
    "feDiffuseLighting",
    "feDisplacementMap",
    "feDistantLight",
    "feDropShadow",
    "feFlood",
    "feFuncA",
    "feFuncB",
    "feFuncG",
    "feFuncR",
    "feGaussianBlur",
    "feMerge",
    "feMergeNode",
    "feMorphology",
    "feOffset",
    "fePointLight",
    "feSpecularLighting",
    "feSpotLight",
    "feTile",
    "feTurbulence",
}
# Notes that drawing tools leave for themselves. Browsers ignore them.
TOOLS = (
    "http://www.inkscape.org/",
    "http://sodipodi.sourceforge.net/",
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "http://creativecommons.org/ns#",
    "http://web.resource.org/cc/",
    "http://purl.org/dc/",
    "http://ns.adobe.com/",
    "http://www.serif.com/",
    "http://www.bohemiancoding.com/sketch/",
)


def images_in(content: dict[str, Any]) -> Iterator[tuple[Path, str]]:
    """Every image in a saved Problem: the field that names it, and its file name."""
    yield from _question_images(content)
    for part in ("solution_steps", "alternate_explanations"):
        yield from _inside(part, enumerate(content[part]))
    yield from _inside("hints", content["hints"].items())


def question_images(content: dict[str, Any]) -> set[str]:
    """What a student may see from the start. The others give something away."""
    return {name for _, name in _question_images(content)}


@dataclass(frozen=True)
class LinkedImage:
    link: str
    alt: str


def linked(named: dict[str, str] | None, stored: dict[str, str]) -> LinkedImage | None:
    """An image that this person may see, ready to load. `stored` is the version's `images`."""
    if named is None:
        return None
    file = named["file"]
    return LinkedImage(links_to({file: stored[file]})[file], named["alt"])


def _question_images(content: dict[str, Any]) -> Iterator[tuple[Path, str]]:
    for number, image in enumerate(content["images"]):
        yield ("images", number, "file"), image["file"]
    yield from _inside("options", enumerate(content.get("options", ())))


def _inside(part: str, items: Any) -> Iterator[tuple[Path, str]]:
    for key, item in items:
        if isinstance(item, dict) and item.get("image"):  # a Hint can be plain text
            yield (part, key, "image", "file"), item["image"]["file"]


def check_image(name: str, data: bytes) -> str:
    """The name to store it under, which is the same for the same picture. Raises NotReadable."""
    suffix = PurePath(name).suffix
    if suffix not in (".svg", ".png", ".jpg", ".jpeg"):
        raise NotReadable("Use an SVG, PNG or JPG file.")
    if not data:
        raise NotReadable(f"{name} is empty.")
    if suffix == ".svg":
        _check_svg(name, data)
    else:
        width = _png_width(name, data) if suffix == ".png" else _jpg_width(name, data)
        if width > MAX_WIDTH:
            raise NotReadable(f"{name} is {width} pixels wide. The limit is {MAX_WIDTH}.")
    return hashlib.sha256(data).hexdigest() + suffix


def _png_width(name: str, data: bytes) -> int:
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise NotReadable(f"{name} isn't a PNG, whatever its name says. Export it again.")
    if data[12:16] != b"IHDR" or b"IEND" not in data:
        raise NotReadable(f"{name} is damaged. Export it again.")
    return int.from_bytes(data[16:20])


def _jpg_width(name: str, data: bytes) -> int:
    if not data.startswith(b"\xff\xd8\xff"):
        raise NotReadable(f"{name} isn't a JPG, whatever its name says. Export it again.")
    place = 2
    # Step over each part until the one that holds the size.
    while len(data) >= place + 9 and data[place] == 0xFF:
        kind = data[place + 1]
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[place + 7 : place + 9])
        # Some files have spare 0xFF bytes between parts.
        place += 1 if kind == 0xFF else 2 + int.from_bytes(data[place + 2 : place + 4])
    raise NotReadable(f"{name} is damaged. Export it again.")


def _check_svg(name: str, data: bytes) -> None:
    def refuse(what: str) -> None:
        raise NotReadable(
            f"{what} can't be used in an SVG. Export {name} as a plain SVG, with only shapes and"
            " text."
        )

    open_elements: list[str] = []
    styles: list[str] = []

    def start(element: str, attributes: dict[str, str]) -> None:
        space, _, local = element.rpartition(" ")
        if not open_elements and element != f"{SVG} svg":
            raise NotReadable(f"{name} isn't an SVG. Export it again.")
        open_elements.append(element)
        if space.startswith(TOOLS):
            return
        if space != SVG or local not in ELEMENTS:
            refuse(f"<{local[:40]}>")
        for attribute, value in attributes.items():
            if attribute.lower().startswith("on"):
                refuse("Code that runs")
            if attribute == f"{XML} base" or (
                attribute in HREFS and not value.strip().startswith("#")
            ):
                refuse("A link")
            if " " not in attribute and _reaches_out(value):
                refuse("A style from another file")

    def end(_: str) -> None:
        if open_elements.pop() == f"{SVG} style" and _reaches_out("".join(styles)):
            refuse("A style from another file")

    def characters(text: str) -> None:
        if open_elements[-1] == f"{SVG} style":
            styles.append(text)

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = characters
    parser.EntityDeclHandler = lambda *_: refuse("An <!ENTITY> shortcut")
    parser.ProcessingInstructionHandler = lambda *_: refuse("A <? ?> instruction")
    try:
        parser.Parse(data, True)
    except (expat.ExpatError, ValueError, LookupError) as error:  # the last two: odd encodings
        raise NotReadable(f"{name} isn't an SVG, or it is damaged. Export it again.") from error


def _reaches_out(style: str) -> bool:
    """Whether a style can load another file. A backslash can spell a hidden `url` or `@import`."""
    plain = style.lower()
    if "\\" in plain or re.search(r"@import|image-set\(|image\(|src\(", plain):
        return True
    return any(not after.lstrip(" \t\r\n'\"").startswith("#") for after in plain.split("url(")[1:])
