"""The icon a phone shows for Lamplighter on its home screen, drawn in code, and the manifest that names it.

Every address in the manifest is relative to it, so Lamplighter can be added from under any path.
"""
import struct, zlib

SIZES = {"apple-touch-icon.png": 180, "icon-192.png": 192, "icon-512.png": 512}
MANIFEST = {
    "id": "lamplighter", "name": "Lamplighter", "short_name": "Lamplighter", "start_url": "./", "scope": "./",
    "display": "standalone", "background_color": "#04060c", "theme_color": "#04060c",
    "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png"},
              {"src": "icon-512.png", "sizes": "512x512", "type": "image/png"}],
}


def png(size):
    """A PNG touch icon: night sky, a tree of glowing bulbs, a warm star on top."""
    cols = [(255, 40, 30), (40, 200, 70), (255, 150, 30), (70, 110, 255), (255, 90, 170)]
    bulbs = [(0.5, 0.17, (255, 200, 120))]
    for row in range(5):
        y = 0.30 + row * 0.13
        half = 0.07 + row * 0.07
        n = row + 2
        for k in range(n):
            x = 0.5 - half + 2 * half * k / (n - 1)
            bulbs.append((x, y, cols[(row + k) % len(cols)]))
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            fx, fy = (x + 0.5) / size, (y + 0.5) / size
            r, g, b = 4 + 8 * fy, 6 + 10 * fy, 12 + 22 * fy
            for bx, by, (cr, cg, cb) in bulbs:
                d2 = ((fx - bx) ** 2 + (fy - by) ** 2) / 0.0011
                a = 1.0 if d2 < 1 else min(1.0, 0.45 / d2)
                r, g, b = r + (cr - r) * a, g + (cg - g) * a, b + (cb - b) * a
            row += bytes([int(min(255, r)), int(min(255, g)), int(min(255, b))])
        rows.append(bytes(row))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))
