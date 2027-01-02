"""Two-layer deterministic OpenRaster test card for export in Krita."""

import struct
import zipfile
import zlib

RED = (255, 0, 0, 255)
BLUE = (0, 0, 255, 255)
CLEAR = (0, 0, 0, 0)
WIDTH, HEIGHT = 96, 64


def pixel(x, y):
    return RED if 9 <= x < 41 and 18 <= y < 50 else CLEAR


def png(fill):
    def block(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    header = struct.pack(">IIBBBBB", WIDTH, HEIGHT, 8, 6, 0, 0, 0)
    rows = b"".join(b"\0" + b"".join(bytes(fill(x, y)) for x in range(WIDTH)) for y in range(HEIGHT))
    return (
        b"\x89PNG\r\n\x1a\n"
        + block(b"IHDR", header)
        + block(b"IDAT", zlib.compress(rows))
        + block(b"IEND", b"")
    )


def make():
    with zipfile.ZipFile("layers.ora", "x") as f:
        f.writestr("mimetype", "image/openraster")
        f.writestr(
            "stack.xml",
            f'<image w="{WIDTH}" h="{HEIGHT}" version="0.0.3"><stack>'
            '<layer name="card" src="data/card.png" opacity="1.0"/>'
            '<layer name="base" src="data/base.png" opacity="1.0"/>'
            "</stack></image>",
        )
        f.writestr("data/base.png", png(lambda x, y: BLUE))
        f.writestr("data/card.png", png(pixel))
    return b"".join(
        bytes(pixel(x, y) if pixel(x, y) != CLEAR else BLUE) for y in range(HEIGHT) for x in range(WIDTH)
    )


# A static viewport, channel swap or stale color cannot satisfy the sequence.
SEQUENCE = ((2, False), (0, True), (1, False), (2, True))
SIDE = 288


def region(data, channel):
    assert len(data) == SIDE * SIDE * 4
    other = (channel + 1) % 3
    last = (channel + 2) % 3

    def hit(offset):
        c = data[offset + channel]
        return c > 85 and c - max(data[offset + other], data[offset + last]) >= 40

    middle = SIDE // 2
    h = sum(hit(4 * (middle * SIDE + k)) for k in range(SIDE))
    v = sum(hit(4 * (k * SIDE + middle)) for k in range(SIDE))
    return hit(4 * (middle * SIDE + middle)), h, v


def matches(data, i):
    channel, vertical = SEQUENCE[i]
    center, h, v = region(data, channel)
    wide, narrow = (v, h) if vertical else (h, v)
    return center and narrow >= 24 and wide >= 1.55 * narrow
