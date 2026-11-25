#!/usr/bin/env python3
"""Unpack an NSO executable into a flat memory image for disassembly (TODO item 19).

Read-only on the input, standard library. The image is game code: write it only under the ignored
decomp/ folder or a scratch directory, never into the repository.

NSO layout: magic "NSO0", flags at 0xC (bit i set: segment i is LZ4-compressed), three segment
headers at 0x10 (file offset, memory offset, decompressed size), the .bss size at 0x3C, the build
ID at 0x40 and the compressed sizes at 0x60. The image places each segment at its memory offset.

Disassemble at the runtime base the loader logged for `main` (the inventory's module record), so
addresses match the program counters GDB reports:

    python3 tools/nso_image.py decomp/exefs/main decomp/main.img
    aarch64-linux-gnu-objdump -D -b binary -m aarch64 --adjust-vma=0x80004000 \\
        --stop-address=$((0x80004000 + TEXT_SIZE)) decomp/main.img > decomp/main.S

TEXT_SIZE is printed by this tool.
"""

import argparse
import struct
import sys


def lz4_block(src, size):
    """Decompress one LZ4 block (no frame header) of known decompressed size."""
    out = bytearray()
    i = 0
    while i < len(src):
        token = src[i]
        i += 1
        length = token >> 4
        if length == 15:
            while True:
                b = src[i]
                i += 1
                length += b
                if b != 255:
                    break
        out += src[i : i + length]
        i += length
        if i >= len(src):
            break
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        match = token & 15
        if match == 15:
            while True:
                b = src[i]
                i += 1
                match += b
                if b != 255:
                    break
        match += 4
        start = len(out) - offset
        if offset == 0 or start < 0:
            raise ValueError("bad LZ4 match offset")
        for k in range(match):
            out.append(out[start + k])
    if len(out) != size:
        raise ValueError(f"LZ4 block gave {len(out)} bytes, expected {size}")
    return bytes(out)


def unpack(raw):
    """Return (image, build_id, segments) with segments as (memory offset, size)."""
    if raw[:4] != b"NSO0":
        raise ValueError("not an NSO file")
    flags = struct.unpack_from("<I", raw, 0xC)[0]
    segments = []
    for i in range(3):
        file_off, mem_off, size = struct.unpack_from("<III", raw, 0x10 + i * 0x10)
        stored = struct.unpack_from("<I", raw, 0x60 + i * 4)[0]
        data = raw[file_off : file_off + stored]
        if flags & (1 << i):
            data = lz4_block(data, size)
        segments.append((mem_off, data))
    bss = struct.unpack_from("<I", raw, 0x3C)[0]
    end = segments[2][0] + len(segments[2][1]) + bss
    image = bytearray((end + 0xFFF) & ~0xFFF)
    for off, data in segments:
        image[off : off + len(data)] = data
    build_id = raw[0x40:0x60].hex()
    return bytes(image), build_id, [(off, len(data)) for off, data in segments]


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("nso")
    ap.add_argument("image")
    args = ap.parse_args(argv)
    with open(args.nso, "rb") as stream:
        image, build_id, segments = unpack(stream.read())
    with open(args.image, "xb") as stream:
        stream.write(image)
    print(f"build_id {build_id}")
    for name, (off, size) in zip(("text", "rodata", "data"), segments):
        print(f"{name} offset {off:#x} size {size:#x}")
    print(f"TEXT_SIZE {segments[0][1]:#x}")


if __name__ == "__main__":
    sys.exit(main())
