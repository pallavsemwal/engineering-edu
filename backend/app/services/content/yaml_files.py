"""Read YAML exactly as written, and remember the line of every field.

YAML tools usually guess types, so `No` becomes false and `1.50` becomes 1.5. Here every value
stays text, and format.py turns the ones that should be numbers into numbers.
"""

from typing import Any

import yaml

Path = tuple[str | int, ...]

# What PyYAML says, and what an author needs to hear.
PLAIN_WORDS = (
    ("'\\t'", "There is a tab here. Indent with spaces instead."),
    (
        "mapping values are not allowed",
        "There is a ':' inside this text, or the indentation is wrong. Put the text after a | "
        "on its own indented line.",
    ),
    ("special characters", "There is a hidden character here that can't be used. Retype the text."),
)


class NotReadable(Exception):
    """The file can't be read. The message is plain English for the author."""

    def __init__(self, message: str, line: int | None = None, field: str | None = None) -> None:
        super().__init__(message)
        self.message, self.line, self.field = message, line, field


def read_yaml(raw: bytes) -> tuple[dict[str, Any], dict[Path, int]]:
    """The file's data, and the line each field is on."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise NotReadable("This file isn't saved as UTF-8 text.") from error
    try:
        root = yaml.compose(text, Loader=yaml.BaseLoader)
        if root is None:
            raise NotReadable("This file is empty.")
        if not isinstance(root, yaml.MappingNode):
            raise NotReadable("This file should be a list of fields, such as 'name: Torque'.", 1)
        lines: dict[Path, int] = {(): 1}
        data: dict[str, Any] = _read(root, (), lines, set())
    except RecursionError as error:
        raise NotReadable("This file has too many nested brackets or levels.") from error
    except yaml.YAMLError as error:
        raise _explain(error, text) from error
    return data, lines


def _read(node: yaml.Node, path: Path, lines: dict[Path, int], seen: set[int]) -> Any:
    if id(node) in seen:
        # Shortcuts can also make a tiny file expand without end.
        raise NotReadable("Write this out in full. & and * shortcuts can't be used.", _line(node))
    seen.add(id(node))
    if isinstance(node, yaml.ScalarNode):
        return node.value
    if isinstance(node, yaml.SequenceNode):
        items = []
        for number, item in enumerate(node.value):
            lines[(*path, number)] = _line(item)
            items.append(_read(item, (*path, number), lines, seen))
        return items
    fields: dict[str, Any] = {}
    for key, value in node.value:
        if not isinstance(key, yaml.ScalarNode):
            raise NotReadable("This field name isn't plain text.", _line(key))
        here = (*path, key.value)
        if key.value in fields:
            raise NotReadable("This field is written twice.", _line(key), show(here))
        lines[here] = _line(key)
        fields[key.value] = _read(value, here, lines, seen)
    return fields


def show(path: Path) -> str:
    """A field the way an author counts: the first item in a list is 1."""
    shown = ""
    for part in path:
        shown += f"[{part + 1}]" if isinstance(part, int) else f".{part}"
    return shown.removeprefix(".")


def _line(node: yaml.Node) -> int:
    line: int = node.start_mark.line
    return line + 1


def _explain(error: yaml.YAMLError, text: str) -> NotReadable:
    mark = getattr(error, "problem_mark", None)
    line = mark.line + 1 if mark else None
    if isinstance(error, yaml.reader.ReaderError):
        line = text.count("\n", 0, error.position) + 1
    said = str(error)
    for theirs, ours in PLAIN_WORDS:
        if theirs in said:
            return NotReadable(ours, line)
    reason = getattr(error, "problem", None) or "it can't be read"
    return NotReadable(f"This isn't valid YAML at or just before this line: {reason}.", line)
