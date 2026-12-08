"""Render the original neutral book icon using only Python's standard library."""

import struct
import zlib
from pathlib import Path

SIZE = 256


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def main():
    rows = bytearray()
    for y in range(SIZE):
        rows.append(0)
        for x in range(SIZE):
            color = (25, 82, 124, 255)
            if 40 <= x < 216 and 54 <= y < 202:
                color = (245, 249, 253, 255)
            if 124 <= x < 132 and 54 <= y < 202:
                color = (75, 145, 178, 255)
            if (56 <= x < 108 or 148 <= x < 200) and any(
                a <= y < a + 6 for a in (82, 108, 134, 160)
            ):
                color = (75, 145, 178, 255)
            rows.extend(color)
    data = b"\x89PNG\r\n\x1a\n"
    data += chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0))
    data += chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b"")
    target = Path(__file__).resolve().parents[1] / "custom_components/schoolsoft/brand/icon.png"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(data)


if __name__ == "__main__":
    main()
