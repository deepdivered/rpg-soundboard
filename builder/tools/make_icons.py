"""Draws the app icons (a 4x4 grid of lit keys) as PNG files into app/static/icons.

Run: python3 tools/make_icons.py   (no extra libraries needed)
"""
import os
import struct
import zlib

BG = (0x16, 0x16, 0x1C)
# board default colors: effect orange, music purple, scene green, stop red, volume teal, duck sky
KEYS = [
    (255, 140, 0), (160, 64, 255), (0, 200, 90), (255, 140, 0),
    (0, 180, 170), (255, 140, 0), (160, 64, 255), (60, 170, 255),
    (160, 64, 255), (0, 200, 90), (255, 140, 0), (0, 180, 170),
    (255, 50, 50), (60, 170, 255), (0, 200, 90), (160, 64, 255),
]


def draw(size, inset):
    """inset: share of the edge kept empty (maskable icons need a safe middle area)."""
    px = [[BG] * size for _ in range(size)]
    area = size * (1 - 2 * inset)
    step = area / 4
    key = step * 0.78
    r = key * 0.22
    for i, col in enumerate(KEYS):
        x0 = size * inset + (i % 4) * step + (step - key) / 2
        y0 = size * inset + (i // 4) * step + (step - key) / 2
        for y in range(int(y0), int(y0 + key) + 1):
            for x in range(int(x0), int(x0 + key) + 1):
                if not (0 <= x < size and 0 <= y < size):
                    continue
                # rounded corners
                cx = min(max(x + 0.5, x0 + r), x0 + key - r)
                cy = min(max(y + 0.5, y0 + r), y0 + key - r)
                d = ((x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2) ** 0.5
                a = max(0.0, min(1.0, r - d + 0.5)) if d > 0 else 1.0
                if a > 0:
                    px[y][x] = tuple(int(c * a + b * (1 - a)) for c, b in zip(col, BG))
    return px


def png(px):
    h, w = len(px), len(px[0])
    raw = b"".join(b"\x00" + bytes(v for p in row for v in p) for row in px)

    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def main():
    out = os.path.join(os.path.dirname(__file__), "..", "app", "static", "icons")
    os.makedirs(out, exist_ok=True)
    for name, size, inset in (("icon-192.png", 192, 0.08), ("icon-512.png", 512, 0.08),
                              ("maskable-512.png", 512, 0.18), ("apple-touch-icon.png", 180, 0.08)):
        with open(os.path.join(out, name), "wb") as f:
            f.write(png(draw(size, inset)))
        print(name)


if __name__ == "__main__":
    main()
