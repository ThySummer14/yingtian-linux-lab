"""Check five manually recorded taps against the four Omarchy orientation candidates."""

import argparse

FULL = 65535
TARGETS = ((0, 0), (FULL, 0), (FULL, FULL), (0, FULL), (FULL // 2, FULL // 2))


def scale(value, low, high):
    if not low <= value <= high or high <= low:
        raise ValueError("coordinate outside the declared sensor range")
    return (value - low) * FULL // (high - low)


def orient(point, transform):
    x, y = point
    return ((x, y), (FULL - y, x), (FULL - x, FULL - y), (y, FULL - x))[transform]


def fit(points, x_range=(0, FULL), y_range=(0, FULL)):
    """Return the unique input transform. Refuse mirrors, missing contact and inconsistent taps."""
    if len(points) != len(TARGETS):
        raise ValueError("need top-left, top-right, bottom-right, bottom-left, then centre")
    raw = [(scale(x, *x_range), scale(y, *y_range)) for x, y in points]
    matches = []
    for transform in range(4):
        errors = [
            abs(seen - goal)
            for point, target in zip(raw, TARGETS)
            for seen, goal in zip(orient(point, transform), target)
        ]
        if max(errors) <= FULL * 6 // 100:
            matches.append(transform)
    if len(matches) != 1:
        raise ValueError("no unique rotation within 6% on both axes")
    return matches[0]


def viewport(canvas, panel):
    """Largest centred, even-pixel viewport at the source aspect ratio (rounded to two pixels)."""
    w, h = canvas
    pw, ph = panel
    if min(w, h, pw, ph) < 2 or pw % 2 or ph % 2:
        raise ValueError("an even panel and positive two-dimensional canvas are required")
    if w * ph >= h * pw:
        width, height = pw, 2 * ((h * pw + w) // (2 * w))
    else:
        width, height = 2 * ((w * ph + h) // (2 * h)), ph
    if min(width, height) < 2:
        raise ValueError("viewport too thin")
    return ((pw - width) // 2, (ph - height) // 2, width, height)


def screen_point(point, area):
    """Convert physical panel pixels to normalized input. Ignore taps in the margins."""
    x, y = point
    left, top, width, height = area
    if not (left <= x < left + width and top <= y < top + height):
        return None
    return (scale(x, left, left + width - 1), scale(y, top, top + height - 1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--x", type=int, nargs=2, default=(0, FULL), metavar=("MIN", "MAX"))
    parser.add_argument("--y", type=int, nargs=2, default=(0, FULL), metavar=("MIN", "MAX"))
    parser.add_argument("xy", type=int, nargs=10, help="pairs from upper left, clockwise, then centre")
    args = parser.parse_args()
    try:
        transform = fit(list(zip(args.xy[::2], args.xy[1::2])), args.x, args.y)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"candidate input transform = {transform}")


if __name__ == "__main__":
    main()
