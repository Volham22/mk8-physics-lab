"""NSO unpacker on a synthetic file only: no game code."""

import importlib.util
import struct
import sys
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"


def load_tool(name):
    sys.path.insert(0, str(TOOLS))
    spec = importlib.util.spec_from_file_location(name, TOOLS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


nso = load_tool("nso_image")

# "abcd", then a match of 8 bytes at offset 4, then a final literal "x".
BLOCK = bytes([0x44]) + b"abcd" + bytes([4, 0]) + bytes([0x10]) + b"x"
PLAIN = b"abcdabcdabcdx"


def synthetic():
    header = bytearray(0x100)
    header[:4] = b"NSO0"
    struct.pack_into("<I", header, 0xC, 0b001)
    segments = [(BLOCK, 0x0, len(PLAIN)), (b"RO", 0x1000, 2), (b"DATA", 0x2000, 4)]
    blob, cursor = b"", len(header)
    for i, (stored, mem, size) in enumerate(segments):
        struct.pack_into("<III", header, 0x10 + i * 0x10, cursor, mem, size)
        struct.pack_into("<I", header, 0x60 + i * 4, len(stored))
        blob += stored
        cursor += len(stored)
    struct.pack_into("<I", header, 0x3C, 0x10)
    header[0x40:0x44] = b"\x12\x34\x56\x78"
    return bytes(header) + blob


class NsoImageTest(unittest.TestCase):
    def test_lz4_block(self):
        self.assertEqual(nso.lz4_block(BLOCK, len(PLAIN)), PLAIN)

    def test_lz4_size_mismatch(self):
        with self.assertRaises(ValueError):
            nso.lz4_block(BLOCK, len(PLAIN) + 1)

    def test_unpack_places_segments(self):
        image, build_id, segments = nso.unpack(synthetic())
        self.assertEqual(image[: len(PLAIN)], PLAIN)
        self.assertEqual(image[0x1000:0x1002], b"RO")
        self.assertEqual(image[0x2000:0x2004], b"DATA")
        self.assertEqual(len(image), 0x3000)
        self.assertTrue(build_id.startswith("12345678"))
        self.assertEqual(segments[0], (0, len(PLAIN)))

    def test_rejects_other_files(self):
        with self.assertRaises(ValueError):
            nso.unpack(b"ELF" + bytes(0x100))


if __name__ == "__main__":
    unittest.main()
