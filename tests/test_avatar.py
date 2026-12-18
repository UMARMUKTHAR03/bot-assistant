import base64
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from backend.assistant_state import AssistantState
from backend.avatar import SIGNATURE, SIZE, clean_thumbnail


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def sample_png(size=SIZE, row_filter=0):
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    row = bytes([row_filter]) + b"\x33\x66\x99" * size
    return (
        SIGNATURE + chunk(b"IHDR", header) + chunk(b"tEXt", b"Owner\x00Synthetic metadata")
        + chunk(b"IDAT", zlib.compress(row * size)) + chunk(b"IEND", b"")
    )


class AvatarTests(unittest.TestCase):
    def test_validation_strips_metadata_and_rejects_other_input(self):
        thumbnail = clean_thumbnail(base64.b64encode(sample_png()).decode())
        self.assertNotIn(b"Synthetic metadata", thumbnail)
        for source in (b"<svg/>", sample_png(size=161), sample_png(row_filter=5), sample_png()[:-1]):
            with self.subTest(source=source[:12]), self.assertRaises(ValueError):
                clean_thumbnail(base64.b64encode(source).decode())

    def test_saved_image_persists_independently_of_preset_selection(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as directory:
            database = Path(directory) / "disposable.sqlite3"
            state = AssistantState(database)
            with self.assertRaises(ValueError):
                state.change({"action": "avatar", "avatar": "custom"})
            profile = state.change({
                "action": "avatar", "avatar": "custom",
                "image": base64.b64encode(sample_png()).decode(),
            })
            self.assertEqual(profile["avatar"], "custom")
            self.assertNotIn("image", profile)
            restarted = AssistantState(database)
            self.assertEqual(restarted.profile()["customAvatar"], profile["customAvatar"])
            self.assertNotIn(b"Synthetic metadata", restarted.avatar_image())
            self.assertEqual(restarted.change({"action": "avatar", "avatar": "star"})["avatar"], "star")
            restored = restarted.change({"action": "avatar", "avatar": "custom"})
            self.assertEqual(restored["customAvatar"], profile["customAvatar"])
