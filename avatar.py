"""Accept only small, canonical PNG thumbnails from the avatar picker."""

import base64
import binascii
import struct
import zlib


SIZE = 160
MAX_PNG_BYTES = 128 * 1024
MAX_AVATAR_REQUEST = 180 * 1024
SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def clean_thumbnail(encoded):
    if not isinstance(encoded, str) or len(encoded) > MAX_AVATAR_REQUEST:
        raise ValueError("Choose a smaller avatar image.")
    try:
        png = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid avatar image.") from exc
    if not png.startswith(SIGNATURE) or len(png) > MAX_PNG_BYTES:
        raise ValueError("Invalid avatar thumbnail.")

    offset = len(SIGNATURE)
    header = None
    compressed = bytearray()
    ended = False
    while offset + 12 <= len(png):
        size = struct.unpack_from(">I", png, offset)[0]
        end = offset + size + 12
        if end > len(png):
            break
        kind = png[offset + 4:offset + 8]
        content = png[offset + 8:end - 4]
        crc = struct.unpack_from(">I", png, end - 4)[0]
        if zlib.crc32(kind + content) != crc:
            break
        offset = end
        if kind == b"IHDR" and header is None and offset == len(SIGNATURE) + 25 and size == 13:
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", content)
            if (width, height, depth, compression, filtering, interlace) != (SIZE, SIZE, 8, 0, 0, 0) or color not in (2, 6):
                break
            header = content
            row_size = SIZE * (3 if color == 2 else 4) + 1
        elif kind == b"IDAT" and header is not None:
            compressed.extend(content)
        elif kind == b"IEND" and not size and offset == len(png):
            ended = True
            break
        elif header is None or not kind[:1].islower():
            break
    if not ended or not compressed:
        raise ValueError("Invalid avatar thumbnail.")

    decoder = zlib.decompressobj()
    expected = row_size * SIZE
    try:
        scanlines = decoder.decompress(compressed, expected + 1)
    except zlib.error as exc:
        raise ValueError("Invalid avatar pixels.") from exc
    if len(scanlines) != expected or not decoder.eof or decoder.unused_data or any(
        value > 4 for value in scanlines[::row_size]
    ):
        raise ValueError("Invalid avatar pixels.")

    return SIGNATURE + _chunk(b"IHDR", header) + _chunk(b"IDAT", compressed) + _chunk(b"IEND", b"")
