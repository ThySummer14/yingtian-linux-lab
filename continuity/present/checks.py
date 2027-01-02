"""Validate a four-frame Reims transfer without logging pixel data or device names."""

from deploy.common import require


def metal_result(route, mode, page, code, raw):
    require(route in ("reader", "ahb", "mixed") and mode in ("metal", "metal-red"), "unknown BGRA case")
    require(page in (4096, 16384), "unexpected page size")
    changes = 2 if mode == "metal-red" else 0
    handles, callbacks, switches = {"reader": (2, 0, 0), "ahb": (2, 4, 0), "mixed": (4, 2, 1)}[route]
    prefix = f"present {route} {mode} {page} "
    expected = (7, changes, 0, 0, 0, changes, 163, handles, 4, callbacks, 2, switches)
    require(
        code == changes and raw.strip() == prefix + " ".join(map(str, expected)),
        f"Unexpected BGRA delivery result for {route}/{mode}",
    )
    keys = (
        "reads",
        "red",
        "alpha",
        "green_blue",
        "padding",
        "blended",
        "stride",
        "handles",
        "releases",
        "callbacks",
        "held",
        "switches",
    )
    return dict(zip(keys, map(int, raw.strip().removeprefix(prefix).split())))
