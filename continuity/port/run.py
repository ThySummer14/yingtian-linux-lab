"""Compile and exercise four HackiOS host tests with synthetic tablet data."""

import argparse
import json
import re
import subprocess
import tempfile
from pathlib import Path

from . import alignment, sources

HERE = Path(__file__).resolve().parent
SAVED = HERE / "results.json"


def once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"fixture anchor changed: {before}")
    return text.replace(before, after)


def compare(work):
    common = work / "common"
    host = work / "gsi/gsi"
    jm = (host / "gpud/kbase/mali_kbase_uapi.h").read_text()
    csf = (work / "mali_kbase_csf_ioctl.h").read_text()
    if '#include "csf/mali_kbase_csf_ioctl.h"' not in (work / "mali_kbase_ioctl.h").read_text():
        raise ValueError("missing CSF header selection")
    if "vc.major != KBASE_UK_MAJOR" not in (host / "gpud/kbase.cpp").read_text():
        raise ValueError("missing interface check")

    def numbers(text, major, minor):
        def get(pattern):
            return int(re.search(pattern, text, re.MULTILINE)[1])

        return {
            "major": get(r"^#define " + major + r"\s+(\d+)"),
            "minor": get(r"^#define " + minor + r"\s+(\d+)"),
            "version_check_nr": get(r"^#define KBASE_IOCTL_VERSION_CHECK\s+_IOWR\(KBASE_IOCTL_TYPE,\s+(\d+),"),
        }

    start = (common / "osfmk/gsi/gsi_start.c").read_text()
    mmu = (common / "osfmk/gsi/gsi_mmu.c").read_text()
    launcher = (host / "host/launcher.c").read_text()
    if (
        "ub.host_page_size = (uint32_t)sysconf(_SC_PAGESIZE)" not in launcher
        or "ub->host_page_size != ARM_PGBYTES" not in start
        or 'gsi_die("the GSI wants the host' not in start
    ):
        raise ValueError("host page check changed")
    page = int(re.search(r"^#define GSI_HOST_PAGE\s+(\d+)ULL", mmu, re.MULTILINE)[1])

    shared = {}
    for folder, group, names in (
        ("bsd/dev/gsi", "drivers", ("gsi_input.c", "gsi_mali.c")),
        ("osfmk/gsi", "kernel", ("gsi_boot.h", "gsi_gpu.h", "gsi_mmu.c", "gsi_start.c")),
        ("iokit/Kernel", "iokit", ("GsiMali.cpp", "GsiGpu.cpp")),
    ):
        for name in names:
            a = (common / folder / name).read_text()
            b = (host / group / name).read_text()
            if re.sub(r"/\*.*?\*/", "", a, flags=re.DOTALL) != re.sub(r"/\*.*?\*/", "", b, flags=re.DOTALL):
                raise ValueError(f"code mismatch in {name}")
            shared[name] = "identical" if a == b else "block comments differ"

    return {
        "host_page_bytes_from_source": page,
        "jm": numbers(jm, "KBASE_UK_MAJOR", "KBASE_UK_MINOR"),
        "csf": numbers(csf, "BASE_UK_VERSION_MAJOR", "BASE_UK_VERSION_MINOR"),
        "shared": shared,
    }


def invoke(work, *args, code=0):
    result = subprocess.run(args, cwd=work, check=False, capture_output=True, text=True, timeout=60)
    if result.returncode != code:
        raise RuntimeError(f"{args[0]} returned {result.returncode}\n{result.stderr[-1500:]}")
    return result


def scenarios(work, program):
    names = invoke(work, program).stdout.split()
    if not names or len(names) != len(set(names)):
        raise ValueError("missing or duplicate scenarios")
    for name in names:
        result = invoke(work, program, name)
        if result.stderr.split() != [name, "ok"]:
            raise ValueError(f"missing success marker for {name}")
    return names


def build(work):
    tests = "common/tests"
    gpu = "common/iokit/Kernel"
    src = "common/bsd/dev/gsi"
    flags = [
        "-O2",
        "-pthread",
        "-DDARWIN_GSI=1",
        "-DKERNEL",
        f"-I{tests}",
        f"-I{tests}/fakekernel",
        "-Icommon/bsd/dev",
        "-Icommon/bsd",
    ]
    cc = ["clang", "-std=gnu11", *flags]
    cpp = ["clang++", "-std=gnu++17", "-O2", f"-I{gpu}"]
    invoke(work, *cc, "-c", f"{tests}/fakekernel/fakekernel.c", "-o", "fake.o")
    invoke(work, *cc, "-c", f"{src}/gsi_mali.c", "-o", "mali.o")
    invoke(
        work,
        *cpp,
        *flags,
        "-Wno-multichar",
        f"-I{tests}/fakeiokit",
        f"{tests}/gsi_gpu_test.cpp",
        f"{tests}/fakeiokit/fakeiokit.cpp",
        "fake.o",
        "mali.o",
        "-lm",
        "-o",
        "gpu",
    )
    invoke(work, *cpp, f"{tests}/display_pace_test.cpp", "-o", "pace")
    invoke(work, *cpp, HERE / "pause.cpp", "-o", "pause")

    # Only the synthetic modem test uses this separate scratch buffer. Keep its 40-byte RX fixture unchanged.
    fixture = (work / tests / "gsi_drivers_test.c").read_text()
    fixture = once(fixture, "uint8_t rx_pkt[40]", "uint8_t tx_check[sizeof(eth_pkt) - 14], rx_pkt[40]")
    fixture = once(
        fixture,
        "heard(last_socket, rx_pkt, sizeof(eth_pkt) - 14)",
        "heard(last_socket, tx_check, sizeof(tx_check))",
    )
    (work / "fixture.c").write_text(fixture)
    # Only these two pure selection functions from the launcher. No device enumeration or system calls.
    text = (work / "gsi/gsi/host/input.c").read_text()
    begin = text.index("static int\nhas_word(")
    end = text.index("\n}", text.index("static int\ntouch_score(")) + 2
    (work / "score.h").write_text(text[begin:end])
    invoke(work, *cc, "-include", f"{tests}/gsi_kept.h", "-c", f"{src}/gsi_wifi.c", "-o", "wifi.o")
    devices = [f"{src}/gsi_{d}.c" for d in ["disk", "input", "audio", "sensors", "camera", "gnss", "modem"]]
    invoke(
        work,
        *cc,
        "-I.",
        "-Icommon/osfmk/gsi",
        HERE / "tablet.c",
        *devices,
        "fake.o",
        "wifi.o",
        "-lm",
        "-o",
        "drivers",
    )


def panel_fixture(original, width, height, corrupt=False):
    # A 3/4-size, row-padded source is also the launcher's test of the display plane.
    sw, sh = width * 3 // 4, height * 3 // 4
    pitch = (sw * 4 + 255) & ~255
    sizes = {
        "WIDTH": width,
        "HEIGHT": height,
        "SCAN_W": sw,
        "SCAN_H": sh,
        "SCAN_STRIDE": pitch,
        "MEMORY": (sh * pitch * 3 + 65535) & ~65535,
    }
    text = original
    for key, value in sizes.items():
        text, n = re.subn(r"^#define " + key + r"\s+.*$", f"#define {key} {value}", text, flags=re.MULTILINE)
        if n != 1:
            raise ValueError(f"missing display dimension {key}")
    text = once(text, ".vrefresh = 60", ".vrefresh = 144")
    text = once(
        text, "CHECK(display_memory(", 'CHECK(d.mode.vrefresh == 144, "mode");\n\tCHECK(display_memory('
    )
    # Uniform colour alone cannot detect a wrong row pitch. Compare every coordinate including the
    # software fallback, which expands the 3/4-size source with nearest-neighbour sampling.
    text = once(
        text,
        "static void\nlook(int n)",
        """
static int samples, expanded;
#define PIXEL(n,x,y) (COLOUR(n) ^ ((x) | ((y) << 12)))
static void
look(int n)""",
    )
    text = once(
        text,
        "unsigned wrong = 0;",
        """unsigned wrong = 0;
    const int scaled = steps[n].scan && panel.width == WIDTH;
    ++samples;
    expanded += scaled;""",
    )
    text = once(text, "[x] != COLOUR(n);", "[x] != (scaled ? PIXEL(n, x * 3 / 4, y * 3 / 4) : PIXEL(n, x, y));")
    text = once(text, "framebuffer[i] = COLOUR(step);", "framebuffer[i] = PIXEL(step, i % WIDTH, i / WIDTH);")
    text = once(text, "[i] = COLOUR(step);", "[i] = PIXEL(step, i % (SCAN_STRIDE / 4), i / (SCAN_STRIDE / 4));")
    text = once(
        text,
        'fprintf(stderr, "gsi_display_test:',
        'printf("%d %d %u\\n", samples, expanded, ctl.shown);\n\tfprintf(stderr, "gsi_display_test:',
    )
    if corrupt:
        text = once(
            text,
            "ctl.scan_offset = offset;",
            """
        if (samples == 2 && step == 2)
            ((uint32_t *)(void *)(memory + offset))[SCAN_W - 1 + (SCAN_H - 1) * (SCAN_STRIDE / 4)] ^= 1;
        ctl.scan_offset = offset;""",
        )
    return text, pitch


def screens(work):
    tests = work / "gsi/tests"
    base = (tests / "gsi_display_test.c").read_text()

    def run(source, code=0):
        (tests / "panel.c").write_text(source)
        invoke(
            work,
            "clang",
            "-std=gnu11",
            "-O2",
            "-Igsi/gsi/host",
            "-Igsi/gsi/kernel",
            "-Igsi/tests/fakelinux",
            "gsi/tests/panel.c",
            "-o",
            "panel",
        )
        return invoke(work, "./panel", code=code)

    if run(base).stderr.strip() != "gsi_display_test: ok":
        raise ValueError("missing stock display marker")
    rows = {}
    for width, height in ((3408, 2272), (2272, 3408)):
        source, pitch = panel_fixture(base, width, height)
        result = run(source)
        if result.stderr.strip() != "gsi_display_test: ok":
            raise ValueError("missing tablet display marker")
        drm, copied, ack = map(int, result.stdout.split())
        rows[f"{width}x{height}"] = {
            "drm_checks": drm,
            "software_scaled": copied,
            "sf_acknowledged": ack,
            "scan_row_bytes": pitch,
        }
    failure = run(panel_fixture(base, 3408, 2272, True)[0], code=1)
    if failure.stderr.count("FAIL ") != 1 or "step 2: 1 pixels" not in failure.stderr:
        raise ValueError("single-pixel control was not detected as such")
    return rows


def rotations(output):
    # The driver reports the four corners in row-major order, then the centre.
    # Each row below plays those reports back as taps in clockwise screen order.
    points = [tuple(map(int, row[4:].split())) for row in output.splitlines() if row.startswith("tap ")]
    order = ((1, 3, 2, 0), (0, 1, 3, 2), (2, 0, 1, 3), (3, 2, 0, 1))
    if len(points) != 5:
        raise ValueError("incomplete sensor trace")
    return [alignment.fit([points[i] for i in (*row, 4)]) for row in order]


def geometry(work):
    # Only the mapping calculation. This does not instantiate an IOKit framebuffer or select an iOS layout.
    source = (work / "common/iokit/Kernel/MiniIOMobileFramebuffer.cpp").read_text()
    begin = source.index("static bool\npanelSpan(")
    (work / "span.h").write_text(source[begin : source.index("\n}", begin) + 2])
    invoke(work, "clang++", "-std=gnu++17", "-O2", "-I.", HERE / "square.cpp", "-o", "square")
    tree = (work / "gsi/gsi/host/tree.c").read_text()
    phone = tuple(
        int(re.search(r"^#define IDENTITY_SCREEN_" + axis + r"\s+(\d+)", tree, re.MULTILINE)[1])
        for axis in ("WIDTH", "HEIGHT")
    )
    panel = (3408, 2272)

    def square(src, dst):
        result = invoke(work, "./square", *map(str, src), *map(str, dst))
        return list(map(int, result.stdout.split()))

    rows = {}
    for canvas in (phone, phone[::-1], (1704, 1136)):
        area = alignment.viewport(canvas, panel)
        rows[f"{canvas[0]}x{canvas[1]}"] = {
            "full_panel": square(canvas, panel),
            "proposed_viewport": list(area),
            "inside_viewport": square(canvas, area[2:]),
        }
    return rows


def exercise(work):
    interfaces = compare(work)
    build(work)
    groups = {name: scenarios(work, "./" + name) for name in ("pace", "gpu", "drivers")}
    tablet = invoke(work, "./drivers", "tablet")
    marker = tablet.stderr.split()
    if len(marker) != 7 or marker[0] != "tablet" or marker[-1] != "ok":
        raise ValueError("tablet input marker missing")
    keys = ["matching", "axes_transposed", "hypothetical_second_touch", "pen", "events_checked"]
    pause = invoke(work, "./pause").stdout.splitlines()
    return {
        "environment": "synthetic-host-only",
        "commits": [sources.COMMON, sources.GSI, sources.MODEM, sources.MICODE],
        "interfaces": interfaces,
        "cases": groups,
        "driver_fixture": "separate modem TX scratch buffer",
        "tablet": dict(zip(keys, map(int, marker[1:-1]))),
        "input_transform_by_display_transform": rotations(tablet.stdout),
        "first_refresh_us_after_simulated_gap": {hz: int(delay) for hz, delay in map(str.split, pause)},
        "panels": screens(work),
        "centered_square_100px_on_landscape_panel": geometry(work),
        "corrupt_scan_rejected": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--fetch", action="store_true", help="read six pinned source inputs over HTTPS")
    choice.add_argument("--sources", type=Path, help="read the six inputs from this directory offline")
    args = parser.parse_args()
    scratch = HERE.parents[1] / ".work"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=scratch, prefix="hxnu-") as folder:
        work = Path(folder)
        sources.stage(work, args.sources)
        report = exercise(work)
    print(json.dumps(report, indent=2, sort_keys=True))
    if json.dumps(report, sort_keys=True) != json.dumps(json.loads(SAVED.read_text()), sort_keys=True):
        raise SystemExit("observations differ from the saved host experiment")


if __name__ == "__main__":
    main()
