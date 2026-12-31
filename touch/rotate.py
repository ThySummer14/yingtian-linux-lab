"""Verify live gestures at all four transforms, using the actual orientation RPC."""
from pathlib import Path
import json
import os
import runpy
import subprocess
import sys
import time

assert os.getuid() != 0 and Path("/lab/guest/init").is_file()
home = Path(os.environ["XDG_RUNTIME_DIR"])
source = Path("/usr/lib/loa/autorotate.py")
if os.environ["PHASE"] == "plugin":
    source = Path(os.environ["OMARCHY_PATH"]) / "default/android/xiaomi-yingtian/usr/lib/loa/autorotate.py"
apply = runpy.run_path(str(source))["apply_hypr_orientation"]
apply.__globals__.update(OUTPUT_NAME="Virtual-1", HYPR_RUNTIME_DIR=str(home))


def query(kind):
    return json.loads(subprocess.check_output(["hyprctl", "-j", kind], timeout=5))


def await_file(file):
    end = time.monotonic() + 9
    while not file.exists():
        if time.monotonic() >= end:
            raise TimeoutError(file)
        time.sleep(.02)


if sys.argv[1] == "--init":
    assert apply(0)
    sys.exit(0)

report = []
for t in range(4):
    assert apply(t), t
    for _ in range(60):
        monitor, = query("monitors")
        if monitor["transform"] == t:
            break
        time.sleep(.05)
    else:
        raise RuntimeError("compositor did not rotate")
    time.sleep(.25)
    for label, expected in (("three-left", (2, 2)), ("four-right", (1, 1)),
                            ("four-left", (2, 2)), ("three-right", (1, 2))):
        stem = f"t{t}-{label}"
        (home / stem).touch()
        await_file(home / (stem + ".done"))
        desktop = query("activeworkspace")["id"]
        window, = [w["workspace"]["id"] for w in query("clients") if w["address"] == sys.argv[1]]
        print(stem, desktop, window, flush=True)
        report.append(dict(transform=t, swipe=label, desktop=desktop, window=window,
                           expected=list(expected)))
        Path("/out/rotations.json").write_text(json.dumps(report, indent=2) + "\n")
        assert (desktop, window) == expected, report[-1]
assert apply(0)
