"""Recognise exact client events and specific failed controls. Never store server logs."""

import re

from continuity.avd import fingerprint
from continuity.graphics.checks import PROFILES
from deploy.common import json_text, require

from .build import APK, HERE, LIB_DIGEST, NDK_REV, PIN
from .inputs import HEADERS

HELLO = "hello 1073741824 3 3"
COLORS = (("80402010", "ffff0000"), ("00000000", "ff00ffff"))
LIMIT = "Limit(HostMemory { limit: 67108864, held: 16777216, len: 66846720 })"
MISSING = ("shaderInt64", "shaderImageGatherExtended", "shaderInt16", "shaderInt8", "tessellationShader")
BELOW = "the device is below the runtime's floor"
LOW = "host-memory-limit"
CORRUPT = "last-pixel-rejected"
REFUSED = "below-runtime-floor"


def source_digests():
    return fingerprint(
        HERE,
        (
            "handshake.cpp",
            "blit.hpp",
            "layers.hpp",
            "pattern.hpp",
            "headers.json",
            "inputs.py",
            "adapter.py",
            "build.py",
            "checks.py",
            "__main__.py",
        ),
    )


def expected(mode):
    if mode == "swiftshader":
        return ["reims-test: not a Reims HELLO"]
    if mode == "small":
        return [HELLO, "reims-test: completion"]
    require(mode in ("compact", "double", "corrupt"), "unknown fixture")
    count = 2 if mode == "compact" else 1
    events = [HELLO]
    for n, (first, second) in enumerate(COLORS[:count], 1):
        events += ["texture 3408 2272 13824 14080", "render 3408 2272 " + first]
        if mode == "corrupt":
            return events + ["reims-test: texture pixel"]
        events += [
            "texture 2272 3408 9216 9472",
            "render 2272 3408 " + second,
            "blit 3 65024 512",
            f"closed {n} 1 16",
        ]
    return events + [f"success {count}"]


def result(mode, code, output):
    lines = [
        s
        for s in output.splitlines()
        if s.startswith(("hello ", "texture ", "render ", "closed ", "success ", "blit ", "reims-test:"))
    ]
    require(lines == expected(mode), f"{mode}: missing or unexpected client events")
    if mode == "swiftshader":
        require(
            code == 2
            and BELOW in output
            and "rt-refused-no-device" in output
            and all(re.search(r"\." + name + r"\b", output) for name in MISSING),
            "expected a Vulkan feature refusal before HELLO",
        )
        return REFUSED
    if mode == "small":
        require(
            code == 2 and LIMIT in output and "rt-refused-limit" in output,
            "expected the specific 64 MiB consumer limit",
        )
        return LOW
    require(
        "rt-refused" not in output and code == (2 if mode == "corrupt" else 0),
        f"{mode}: unexpected Reims result",
    )
    if mode == "corrupt":
        return CORRUPT
    return lines


def metadata(errors, digests):
    return {
        "schema": 1,
        "sources_sha256": digests,
        "runner": "arm64-v8a AVD 37.2",
        "ndk": NDK_REV,
        "gsi": PIN["commit"],
        "gpud_reims_blob": PIN["files"]["gsi/gpud/reims.cpp"],
        "inputs": {name: pin["commit"] for name, pin in HEADERS["archives"].items()},
        "release": APK["tag"],
        "apk_sha256": APK["sha256"],
        "library_sha256": LIB_DIGEST,
        "stock_compile_diagnostics": errors,
    }


def verify(report, pages=(4096, 16384)):
    paired = {"compact": expected("compact"), "double": expected("double"), "small": LOW, "corrupt": CORRUPT}
    rows = [
        {
            "page_bytes": page,
            "renderer": driver,
            "cases": ({"compact": REFUSED} if driver == "swiftshader" else paired),
        }
        for page in pages
        for driver in PROFILES
    ]
    require(
        json_text(report) == json_text({**metadata(7, source_digests()), "runs": rows}),
        "Reims lab results or inputs changed, inspect the live run",
    )
