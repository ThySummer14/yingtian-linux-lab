"""Synthetic, byte-exact workloads for the pinned Arcturus Vulkan replay ABI.

Each record contains only data produced here. No ROM, screen dump, shader
archive or private Apple frameworks are inputs. All offsets are little-endian.
"""

from struct import pack

MAGIC = b"UARVTRY1"
SLOT = 2  # the first allocation after the driver's own zero buffer
BLOCK = 65536
WIDTH, HEIGHT = 63, 37
PITCH = 256


def padded(data):
    return data + bytes(-len(data) % 8)


def item(kind, slot=0, offset=0, payload=b"", size=None):
    return pack("<IIQQ", kind, slot, offset, len(payload) if size is None else size) + padded(payload)


def op(kind, payload=b""):
    body = padded(payload)
    return pack("<II", kind, len(body) + 8) + body


def rows(opcode, image_id, offset, width=WIDTH, height=HEIGHT, pitch=PITCH, x=0, y=0):
    return op(
        opcode,
        pack(
            "<12I2I3Q",
            image_id,
            0,
            0,
            0,
            1,
            0,
            1,
            0,
            x,
            y,
            width,
            height,
            SLOT,
            0,
            offset,
            pitch,
            pitch * height,
        ),
    )


def image(image_id, fmt, width=WIDTH, height=HEIGHT):
    return op(4, pack("<10I", image_id, 2, fmt, width, height, 1, 1, 1, 1, 4))


def view(image_id, fmt):
    return op(5, pack("<4I4B5I", image_id, image_id, 2, fmt, 2, 3, 4, 5, 0, 1, 0, 1, 4))


def begin(image_id, rgba, width=WIDTH, height=HEIGHT, keep=False):
    target = pack("<4I4d", image_id, 0, 1 if keep else 2, 1, *rgba)
    return op(10, pack("<4I", width, height, 1, 0) + target + bytes(8 * len(target) + 16))


def shader(code, shader_id, stage, uses):
    if code[:4] != b"\x03\x02\x23\x07" or len(code) % 4 or len(code) > 128 * 1024:
        raise ValueError("expected a small SPIR-V module from glslc")
    return op(1, pack("<18I", shader_id, stage, *(uses + [0] * (14 - len(uses))), len(code) // 4, 0) + code)


def compute(code):
    # The device buffer at index 0 is at Vulkan binding 32 (shader.hpp).
    module = shader(code, 31, 2, [0, 0, 1, 1])
    kernel = op(3, pack("<6I", 32, 31, 8, 1, 1, 0))
    dispatch = pack("<8I", 32, 1, 32, 1, 1, 0, 0, 0) + bytes(16)
    binding = pack("<IHHIIQQ", 1, 0, 32, SLOT, 0, 0, 1024)
    return module + kernel + op(13, dispatch + binding)


def batch(code, control="clean"):
    """Construct a session. Distinct poison bytes expose stale data and row padding errors."""
    if control not in ("clean", "one-byte", "one-word", "other-lanes"):
        raise ValueError("unknown control")
    result = [MAGIC, item(2, SLOT, size=BLOCK)]
    expected = {}

    def play(name, initial, stream, offset, want):
        if not stream or not want or len(want) % 4 or len(initial) > BLOCK or offset + len(want) > BLOCK:
            raise ValueError(name)
        expected[name] = len(want) // 4
        result.extend(
            [item(1, payload=name.encode("ascii")), item(4, SLOT, payload=initial), item(5, payload=stream)]
        )
        if name == "fill-copy":
            if control == "one-byte":
                want = b"Y" + want[1:]
            if control == "one-word":
                want = bytes(4) + want[4:]
            if control == "other-lanes":
                result.append(item(7, 9999))
        result.append(item(6, SLOT, offset, want))

    fill = op(15, pack("<IIQQII", SLOT, 0, 0, 4096, 90, 0))
    copy = op(14, pack("<IIQIIQQ", SLOT, 0, 0, SLOT, 0, 4096, 4096))
    play("fill-copy", b"\x11" * 8192, fill + copy, 4096, b"Z" * 4096)

    # Odd width, four bytes of padding per row. The destination guard must survive.
    texels = [bytes((x * 3 + y * 11) % 256 for x in range(WIDTH * 4)) for y in range(HEIGHT)]
    src = b"".join(line + b"\xa5" * 4 for line in texels)
    out = b"".join(line + b"\x35" * 4 for line in texels)
    transfer = image(1, 70) + rows(8, 1, 0) + rows(9, 1, 16384)
    play("rgba-stride", src + b"\x35" * (16384 - len(src) + len(out)), transfer, 16384, out)

    clear = image(2, 80) + view(2, 80) + begin(2, (1, 0, 0, 1)) + op(11) + rows(9, 2, 0)
    bgra = (b"\x00\x00\xff\xff" * WIDTH + b"\x23" * 4) * HEIGHT
    play("bgra-clear", b"\x23" * len(bgra), clear, 0, bgra)

    values = list(range(256))
    data = pack("<256I", *values)
    result_bytes = pack("<256I", *((i * 13 + 17) ^ 0x12345678 for i in values))
    play("compute", data, compute(code), 0, result_bytes)
    return b"".join(result + [item(3, SLOT)]), expected


def prepare(vertex, fragment, width, height, *, blend=False):
    # One colour output. For premultiplied alpha, add src to dst * (1-src.a).
    factors = (1, 0, 0, 1, 5, 1, 5, 15) if blend else (0, 0, 0, 0, 0, 0, 0, 15)
    vs = shader(vertex, 1, 0, [])
    fs = shader(fragment, 2, 1, [0] * 12 + [1])
    pipeline = (
        pack("<14I", 3, 0, 1, 2, 3, 0, 0, 0, 0, 1, 7, 0, 0, 0)
        + bytes(48)
        + pack("<4I", 1, 0, 0, 0)
        + pack("<8I", *factors)
        + bytes(7 * 32 + 62 * 12)
    )
    return vs + fs + op(2, pipeline) + image(4, 80, width, height) + view(4, 80)


def triangle(width, height, clip):
    draw = (
        pack("<10I", 3, 0, 0, 0, 3, 1, 0, 0, 0, 0)
        + bytes(56)
        + pack("<6f4I", 0, 0, width, height, 0, 1, *clip)
        + bytes(40)
    )
    return op(12, draw)


def panel(vertex, fragment, width=3408, height=2272):
    """A full-resolution scissored draw, including the black perimeter and alpha."""
    if (width, height) not in ((3408, 2272), (2272, 3408), (64, 32)):
        raise ValueError("unexpected target")
    nbytes = width * height * 4
    size = ((nbytes + BLOCK - 1) // BLOCK) * BLOCK
    stream = b"".join(
        [
            prepare(vertex, fragment, width, height),
            begin(4, (0, 0, 0, 1), width, height),
            triangle(width, height, (1, 1, width - 2, height - 2)),
            op(11),
            rows(9, 4, 0, width, height, width * 4),
        ]
    )

    black = b"\x00\x00\x00\xff"

    def scanline(green):
        out = bytearray(black)
        for x in range(1, width - 1):
            red = (x // 31) % 2
            out.extend(((red ^ green) * 255, green * 255, red * 255, 255))
        return bytes(out) + black

    stripes = (scanline(0), scanline(1))
    edge = black * width
    pixels = edge + b"".join(stripes[(y // 17) % 2] for y in range(1, height - 1)) + edge
    name = f"panel-{width}x{height}"
    return b"".join(
        [
            MAGIC,
            item(2, SLOT, size=size),
            item(1, payload=name.encode("ascii")),
            item(5, payload=stream),
            item(6, SLOT, payload=pixels),
            item(3, SLOT),
        ]
    ), {name: width * height}


def tiles(vertex, fragment, stale=False):
    """Keep a full BGRA target alive. Reveal one new strip within a 128x128 tile per submission."""
    width, height, x0, y0 = 3408, 2272, 1600, 1072
    data = [MAGIC, item(2, SLOT, size=BLOCK)]
    expected = {}
    pixels = bytearray(b"\x00\x00\x00\xff" * (128 * 128))
    for index in range(8):
        clip = (x0 + 16 * index, y0, 16, 128)
        stream = prepare(vertex, fragment, width, height) if not index else b""
        stream += begin(4, (0, 0, 0, 1), width, height, keep=index > 0)
        if not (stale and index == 7):
            stream += triangle(width, height, clip)
        stream += op(11) + rows(9, 4, 0, 128, 128, 512, x0, y0)
        for y in range(128):
            green = ((y + y0) // 17) % 2
            for x in range(index * 16, index * 16 + 16):
                red = ((x + x0) // 31) % 2
                offset = (y * 128 + x) * 4
                pixels[offset : offset + 4] = bytes(((red ^ green) * 255, green * 255, red * 255, 255))
        name = f"tile-{index + 1}"
        expected[name] = BLOCK // 4
        data.extend(
            [
                item(1, payload=name.encode("ascii")),
                item(4, SLOT, payload=b"\x6d" * BLOCK),
                item(5, payload=stream),
                item(6, SLOT, payload=bytes(pixels)),
            ]
        )
    return b"".join(data + [item(3, SLOT)]), expected


def card_pixels(background):
    """CPU reference in BGRA. Clip the nearest point to the card's inset rectangle."""

    def distance(v):
        center = v + 0.5
        return center - min(max(center, 24), 104)

    r, g, b, a = background
    outside = bytes((b * 255, g * 255, r * 255, a * 255))
    inside = bytes((b * 127, g * 127, 128 + r * 127, 128 + a * 127))
    return b"".join(
        inside if distance(x) ** 2 + distance(y) ** 2 <= 16**2 else outside
        for y in range(128)
        for x in range(128)
    )


def layers(vertex, fragment, drop=False):
    """Read the same tile after a draw, an idle submission and two separate passes."""
    width, height, x0, y0 = 3408, 2272, 1600, 1072
    data = [MAGIC, item(2, SLOT, size=BLOCK)]
    expected = {}
    blue = (0, 0, 1, 1)
    cases = (("mask", (0, 0, 0, 0)), ("blue", blue), ("idle", blue), ("green", (0, 1, 0, 1)), ("split", blue))
    for name, colour in cases:
        stream = prepare(vertex, fragment, width, height, blend=True) if name == "mask" else b""
        stream += begin(4, colour, width, height, keep=name == "idle")
        if name == "split":
            stream += triangle(width, height, (x0, y0, 64, 128)) + op(11)
            stream += begin(4, colour, width, height, keep=not drop)
            stream += triangle(width, height, (x0 + 64, y0, 64, 128))
        elif name != "idle":
            stream += triangle(width, height, (x0, y0, 128, 128))
        stream += op(11) + rows(9, 4, 0, 128, 128, 512, x0, y0)
        pixels = card_pixels(colour)
        expected[name] = len(pixels) // 4
        data.extend(
            [
                item(1, payload=name.encode("ascii")),
                item(4, SLOT, payload=b"\x6d" * BLOCK),
                item(5, payload=stream),
                item(6, SLOT, payload=pixels),
            ]
        )
    return b"".join(data + [item(3, SLOT)]), expected
