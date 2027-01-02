"""Synthetic S12 inputs with a separately specified oracle. All host times are nanoseconds."""

from functools import lru_cache

from deploy.common import require

MS = 1_000_000
PERIOD = 16_666_666
TAIL = 4 * MS
STEP = 32 * MS
NORMAL = [(MS, 4 * MS), (9 * MS, 15 * MS), (16 * MS, 24 * MS)]
# D is a desktop update. C is a macOS cursor update completed locally, with no waits/signals.
STREAMS = {"consecutive": "DDDDD", "cursor": "DCCCDCDCCCCDD", "mixed": "DDDCCDDDD"}
# W/S include a wait or signal. M has a mixed mask, T has no mask, P is a non-Mac.
CONTROLS = ("CC", "CWD", "CSD", "CMD", "CTD", "CPD")
WIDTH, HEIGHT = 256, 40
PITCHES = (2048, 2112, 6208)
ALIGNMENTS = (4096, 16384)


def guest_ids(stream):
    require(stream and set(stream) <= {"D", "C"} and "D" in stream, "Invalid synthetic update sequence")
    return [i for i, kind in enumerate(stream, 1) if kind == "D"]


def swap_counts(stream):
    ids = guest_ids(stream)
    adjacent = [y == x + 1 for x, y in zip(ids, ids[1:])]
    # This is a counterfactual guest +1 filter under a fixed, over-budget workload.
    return {
        "guest_ids": ids,
        "guest_plus_one_model": [sum(adjacent), sum(a and b for a, b in zip(adjacent, adjacent[1:]))],
        "host_ticket": [len(ids) - 1, max(0, len(ids) - 2)],
    }


def frame(index, *, shifts=NORMAL, delta=STEP, ticket=None, swap=None, period=PERIOD, fault=""):
    base = 100 * MS + index * STEP
    items = []
    for j, (start, end) in enumerate(shifts):
        queue = 2 if fault == "queue" and j == 1 else 1
        seq = index * 3 + j + 1 + int(fault == "sequence" and j > 0)
        items.extend((queue, seq, base + start, base + end))
    now = base + delta
    return [
        now,
        now - TAIL,
        period,
        index + 1 if ticket is None else ticket,
        index + 1 if swap is None else swap,
        len(shifts),
        *items,
    ]


def scenarios():
    """Only the third host observation changes, except where wrap or a broken streak requires priming."""

    def one(name, *, busy=0, sends=False, first=1, second=2, weak=False, **kwargs):
        light = [NORMAL[0], (9 * MS, 10 * MS), (11 * MS, 12 * MS)]
        warm = frame(1, swap=second, shifts=light if weak else NORMAL)
        frames = [frame(0, swap=first), warm, frame(2, **kwargs)]
        # (eligible GPU time, structured GPU time, reported total).
        return name, frames, [busy, busy if sends else 0, TAIL + (busy if sends else 0)]

    hot = {"busy": 14 * MS, "sends": True}
    yield one("ordinary", **hot)
    yield one("cursor_skip", swap=9, **hot)
    yield one("wrap_forward", first=0xFFFFFFFD, second=0xFFFFFFFE, swap=1, **hot)
    yield one("last_forward_delta", swap=2 + (1 << 31) - 1, **hot)
    yield one("ambiguous_half_range", swap=2 + (1 << 31))
    yield one("zero", swap=0)
    yield one("duplicate", swap=2)
    yield one("reverse", swap=1)
    yield one("missed_ticket", ticket=4)
    yield one("mode_change", period=8_333_333)
    yield one("mixed_queues", fault="queue")
    yield one("sequence_gap", fault="sequence")
    yield one("overlap", shifts=NORMAL[:2] + [(14 * MS, 24 * MS)])
    yield one("carry_only", shifts=[(MS, 25 * MS)])
    yield one(
        "crossing_excluded", shifts=[NORMAL[0], (6 * MS, 18 * MS), (22 * MS, 30 * MS)], busy=12 * MS, sends=True
    )
    yield one("first_pressure", weak=True, busy=14 * MS)
    for count in (32, 33):
        parts = [(i * 500_000, (i + 1) * 500_000) for i in range(count)]
        yield one(f"parts_{count}", shifts=parts, busy=15_500_000 if count == 32 else 0, sends=count == 32)
    limit = PERIOD * 3 // 4 - TAIL
    for name, duration in (
        ("below_quarter", STEP // 4 - 1),
        ("quarter", STEP // 4),
        ("at_budget", limit),
        ("above_budget", limit + 1),
    ):
        yield one(
            name,
            shifts=[NORMAL[0], (5 * MS, 5 * MS + duration)],
            busy=duration if duration >= STEP // 4 else 0,
            sends=duration > limit,
        )
    for ns in (0, 1):
        yield one(
            "gap_over_limit" if ns else "gap_limit",
            delta=100 * MS + ns,
            shifts=[NORMAL[0], (6 * MS, 31 * MS)],
            busy=0 if ns else 25 * MS,
            sends=not ns,
        )


@lru_cache(maxsize=1)
def pages():
    return tuple(_gray_frames())


def _gray_frames():
    """Bright 512 x 80 source, one possible dark suffix, exact 2 x 2 box average to gray8."""
    for point in (
        None,
        (0, 0),
        (272, 15),
        (304, 13),
        None,
        (304, 13),
        None,
        (128, 16),
        (0, 0),
        (128, 17),
        None,
        (0, 20),
        (272, 15),
        None,
        (120, 78),
        None,
        (128, 78),
    ):
        boundary = 4 * WIDTH * HEIGHT if point is None else point[1] * 2 * WIDTH + point[0]
        # Each of the four source pixels contributes 60 / 4 before the blackout.
        yield bytes(
            15 * sum(index < boundary for index in (p, p + 1, p + 2 * WIDTH, p + 2 * WIDTH + 1))
            for y in range(HEIGHT)
            for x in range(WIDTH)
            for p in [4 * WIDTH * y + 2 * x]
        )


def first_edges(frames):
    """Independent oracle for these 60/30/0 synthetic levels only, no real image input."""
    previous = False
    for index, frame in enumerate(frames):
        require(len(frame) == WIDTH * HEIGHT, "Incomplete gray8 fixture")
        rows = [frame[i : i + WIDTH] for i in range(0, len(frame), WIDTH)]
        counts = [row[20:-20].count(0) for row in rows]
        area = (WIDTH - 40) * HEIGHT
        band = next((i for i, c in enumerate(counts) if 5 * c > 4 * (WIDTH - 40)), None)
        partial = band is not None and area < 100 * sum(counts) < 96 * area
        if partial and not previous:
            found = []
            if 5 <= band < HEIGHT - 1:
                for y in range(band - 3, band + 2):
                    for level in (0, 30):
                        # One source row is black when the reduced row is half bright.
                        at = rows[y].find(bytes([level + 30]) * 8 + bytes([level]) * 8)
                        if at >= 0:
                            found.append([2 * (at + 8), 2 * y + (level // 30)])
            yield [index, found]
        previous = partial


def geometry():
    runs = list(first_edges(pages()))
    counts = [
        [pitch, page, sum(any((y * pitch + 4 * x) % page == 0 for x, y in edges) for _, edges in runs)]
        for page in ALIGNMENTS
        for pitch in PITCHES
    ]
    return {"first_frames": runs, "pitch_page_hits": counts}
