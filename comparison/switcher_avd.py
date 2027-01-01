# SPDX-License-Identifier: GPL-3.0-or-later
"""Observe the pinned switcher's no-privilege UI in an isolated AOSP guest."""

import argparse
import json
import re
import sys
import tempfile
import time
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from study import CACHE, PIN, ROOT, WORK, release_file

PACKAGE = "com.o3lab.switcher"


def outcome(call):
    for _ in range(5):
        filename = "/data/local/tmp/lab-ui.xml"
        rc, _ = call(["shell", "uiautomator dump " + filename], limit=20, must=False)
        if not rc:
            xml = call(["exec-out", "cat", filename])[1]
            nodes = [node for node in ET.fromstring(xml).iter("node") if node.get("package") == PACKAGE]
            message = " ".join(node.get("text", "") for node in nodes)
            retry = [node for node in nodes if node.get("text") == "重新切换" and node.get("enabled") == "true"]
            if retry and "切换失败" in message:
                bounds = [int(v) for v in re.findall(r"\d+", retry[0].get("bounds"))]
                return {"rejected": True, "guidance": "临时 root" in message, "retry_visible": True}, bounds
        time.sleep(1)
    raise RuntimeError("Expected the no-privilege screen and retry button")


def android_shell(call):
    # Read-only controls. Never call ndc or modify Android routing. Discard raw output.
    archive = CACHE / "release.zip"
    with ZipFile(archive) as release, tempfile.TemporaryDirectory() as folder:
        (name,) = [p for p in release.namelist() if p.endswith("/scripts/o3-native")]
        script = Path(folder) / "o3-native"
        script.write_bytes(release.read(name))
        target = "/data/local/tmp/lab-native"
        call(["push", script, target])
        rc = call(["shell", "/system/bin/sh -n " + target], must=False)[0]
    _, lines = call(["shell", "ip rule show"])
    priority = [s for s in lines.splitlines() if re.match(r"^\s*(?:pref\s+)?\d+:", s)]
    _, state = call(["shell", "dumpsys netd"], must=False)
    return {
        "shell_uid": int(call(["shell", "id -u"])[1].strip()),
        "syntax_exit": rc,
        "numeric_priority": any(re.match(r"^\s*\d+:", s) for s in priority),
        "pref_priority": any(s.lstrip().startswith("pref ") for s in priority),
        "physical_match_visible": bool(re.search(r"^\s*\d+\s+PHYSICAL\b", state, re.MULTILINE)),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="download missing pinned release inputs")
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("The AVD helper requires Python assertions")
    apk = CACHE / "OmarchySwitch.apk"
    release_file(apk.name, PIN["apk"], args.fetch)
    release_file("release.zip", PIN["archives"]["release.zip"], args.fetch)
    sys.path.insert(0, str(ROOT / "idroid/phase2"))
    from android_vm import session

    with session() as (call, device):
        rc, model = call(["shell", "getprop ro.kernel.qemu"])
        if rc or model.strip() != "1":
            raise RuntimeError("Only the disposable emulator is supported")
        if "Success" not in call(["install", "--no-streaming", apk], limit=90)[1]:
            raise RuntimeError("Unable to install the release app in the test image")
        call(["shell", "am start -W -n " + PACKAGE + "/.MainActivity"])
        status, (x0, y0, x1, y1) = outcome(call)
        call(["shell", f"input tap {(x0 + x1) // 2} {(y0 + y1) // 2}"])
        retry, _ = outcome(call)
        report = {
            "package": PACKAGE,
            "android_shell": android_shell(call),
            "apk_sha256": PIN["apk"]["sha256"],
            "device": {k: device[k] for k in ("abi", "api", "page_bytes", "variant", "renderer")},
            "first": status,
            "after_tap": retry,
        }
    dest = WORK / "results"
    dest.mkdir(exist_ok=True, parents=True)
    file = Path(tempfile.mkdtemp(prefix="switcher-", dir=dest)) / "avd.json"
    file.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print("Recorded", file)


if __name__ == "__main__":
    main()
