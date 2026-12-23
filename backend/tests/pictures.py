"""Small, real picture files for tests."""

import struct
import zlib

SVG = b"""\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 80">
  <line x1="20" y1="60" x2="180" y2="60" stroke="black"/>
  <text x="170" y="20">10 N</text>
</svg>
"""


def svg(inside: str, attributes: str = "") -> bytes:
    """An SVG with something in it."""
    text = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9" {attributes}>{inside}</svg>'
    return text.encode()


def png(width: int = 2) -> bytes:
    def chunk(name: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
        )

    header = struct.pack(">IIBBBBB", width, 1, 8, 0, 0, 0, 0)  # one row of grey pixels
    row = zlib.compress(b"\x00" + b"\x80" * width)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", row) + chunk(b"IEND", b"")


def jpg(width: int = 2) -> bytes:
    """Only what says it is a JPG and how large it is. Nothing here has to display it."""
    app = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    frame = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, 1, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app + frame + b"\xff\xd9"
