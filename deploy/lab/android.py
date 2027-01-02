"""Exercise the pinned clients on a disposable AOSP guest, never on port 5037."""

import argparse
import inspect
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

from deploy import assets, backup, device, install, pack, plan
from deploy.common import Problem, json_text, publish, read_json, require

ROOT = Path(__file__).resolve().parents[2]


def ephemeral_target(call):
    # Keep the SHA-pinned phase2 session helper unchanged. A changed closure fails closed.
    ctx = inspect.getclosurevars(call).nonlocals
    port = inspect.getclosurevars(ctx["a"]).nonlocals["server"]
    require(type(port) is int and port > 6000, "unexpected emulator server")
    target = device.Bridge(port).connect()
    require(ctx["device"] == target._serial, "expected the session's synthetic emulator")

    def check():
        target.same()
        require(target.query("getprop ro.kernel.qemu; id -u") == "1\n2000", "expected the unprivileged AVD")

    check()
    return target, check, port


def portable_probe(folder, port, raw):
    tool = folder / "yingtian.pyz"
    publish(tool, pack.build())
    code = """import json,sys
sys.path.insert(0,sys.argv[1])
from deploy import device
from deploy.__main__ import main
import unittest.mock as mock
bridge=device.Bridge(int(sys.argv[2]))
with mock.patch.object(device,'Bridge',return_value=bridge):
    sys.argv=[sys.argv[1],'scan','--output','scan']
    raise SystemExit(main())
"""
    subprocess.run(
        [sys.executable, "-IB", "-c", code, tool, str(port)],
        check=True,
        stdout=subprocess.DEVNULL,
        cwd=folder,
        timeout=150,
    )
    actual = plan.read_record(folder / "scan/device.json")
    require(actual["device"]["free_kib"] and raw["free_kib"], "free space unreadable")
    require(
        actual == plan.record(dict(raw, free_kib=actual["device"]["free_kib"]), "adb"), "portable scan changed"
    )
    detail = read_json(folder / "scan/plan.json")["inspection"]
    rows = detail["gpu"]["devices"]
    require(
        detail["gpu"]["source"] == "live" and rows and len(rows) == len(raw["gpu"]),
        "portable graphic device count mismatch",
    )
    for entry in rows:
        counts = entry["vulkan"]
        require(
            sum(len(counts[k]) for k in ("observed", "below", "conflict", "unknown")) == 82,
            "missing per-device capability",
        )
    require(
        detail["milin"]["status"] == "stop" and not detail["milin"]["host_files"],
        "cannot probe Milin on an AVD",
    )
    require((folder / "scan/index.html").stat().st_size > 0, "missing report")


def exercise_backup(target, check):
    root = "Documents/导出测试 O'3"
    remote = backup.safe_folder(root)
    for sub in ["", "/副 本", "/空文件夹"]:
        require(target.shell("mkdir " + backup.quote(remote + sub))[0] == 0, "AVD fixture directory")
    data = {
        "/笔记 ' $(ignored).txt": b"a\0b\r\nc\xff",
        "/副 本/chapter.bin": bytes(range(256)) * 8192,
        "/空白": b"",
    }
    for name, body in data.items():
        require(
            target.shell("set -C; cat > " + backup.quote(remote + name), payload=body)[0] == 0, "AVD fixture"
        )
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp) / "export"
        stats = backup.export_files(target, root, dest, check)
        require(stats == {"files": len(data), "bytes": sum(map(len, data.values()))}, "export mismatch")
        require(backup.restore_local(dest, Path(temp) / "local") == stats, "local restore mismatch")
        for name, body in data.items():
            require((Path(temp) / "local" / name[1:]).read_bytes() == body, "restored bytes mismatch")
        require(backup.import_files(target, dest, False, check)["state"] == "preview", "preview expected")
        restored = backup.import_files(target, dest, True, check)
        require(restored["state"] == "verified" and restored["directory"] != root, "missing read-back")
        require(
            backup.export_files(target, restored["directory"], Path(temp) / "again", check) == stats,
            "second export",
        )
        require(
            (dest / "manifest.json").read_bytes() == (Path(temp) / "again/manifest.json").read_bytes(),
            "round trip",
        )
        (dest / "files/空白").write_bytes(b"x")
        try:
            backup.import_files(target, dest, True, check)
        except Problem:
            return dict(stats, roundtrip=True, changed_copy_blocked=True)
        raise RuntimeError("damaged export accepted")


def release_dialog(lines):
    """Only dismiss the app's own version alert. Never click Download or persist Skip."""
    current = re.escape(assets.CATALOG["idroid"]["tag"].lstrip("v"))
    pattern = r"iDroid [0-9]+\.[0-9]+\.[0-9]+ is available \(this is " + current + r"\)"
    return (
        3 <= len(lines) <= 5
        and re.fullmatch(pattern, lines[0]) is not None
        and "Download" in lines
        and bool({"Later", "Skip this version"}.intersection(lines))
    )


def screen(call):
    filename = "/data/local/tmp/ylab-panel.xml"
    for _ in range(5):
        rc, _ = call(["shell", "uiautomator dump " + filename], limit=25, must=False)
        if not rc:
            xml = call(["exec-out", "cat", filename])[1]
            nodes = [
                n
                for n in ET.fromstring(xml).iter("node")
                if n.get("package") == assets.CATALOG["idroid"]["package"]
            ]
            if nodes:
                lines = [" ".join(n.get("text", "").split()) for n in nodes if n.get("text", "").strip()]
                if release_dialog(lines):
                    print("Dismissing iDroid update with Back", flush=True)
                    call(["shell", "input", "keyevent", "KEYCODE_BACK"])
                    time.sleep(0.8)
                    continue
                return [n.attrib for n in nodes], lines
        time.sleep(1)
    raise RuntimeError("iDroid screen not found")


def selected(nodes, title):
    """The release puts a label inside a separate checked row in the AOSP tree."""

    def bounds(node):
        numbers = re.findall(r"\d+", node.get("bounds", ""))
        return tuple(map(int, numbers)) if len(numbers) == 4 else None

    labels = [bounds(n) for n in nodes if n.get("text", "").startswith(title + " ")]
    checks = [bounds(n) for n in nodes if n.get("checked") == "true"]
    if len(labels) != 1 or len(checks) != 1 or not labels[0] or not checks[0]:
        return False
    x, y, x1, y1 = labels[0]
    left, top, right, bottom = checks[0]
    return 0 <= left <= x < x1 <= right <= 900 and 0 <= top <= y < y1 <= bottom <= 1440


def welcome_data(lines, title):
    if not {"Welcome to iDroid", "Start", "macOS 27.2.1", "iPadOS 27.2.1"}.issubset(lines):
        return None
    rows = [b for a, b in zip(lines, lines[1:]) if a == title + " 27.2.1"]
    if len(rows) != 1:
        return None
    download = re.search(r"([\d.]+ GB) to download", rows[0])
    return download[1] if download else None


def preflight(call, title, sample):
    from guide import tap_welcome

    time.sleep(2)
    starts = 0
    selections = 0
    entered = False
    download = None
    previous = None
    for _ in range(16):
        nodes, lines = screen(call)
        checking = any("Checking the GPU" in line for line in lines)
        if checking or {"Checking this device", "This device is not supported"}.intersection(lines):
            require(starts and download, "check page before selecting a guest")
            entered = True
            if not checking and any(
                "at least 6 GB" in line or "GPU can draw for " in line or "GPU check could not finish" in line
                for line in lines
            ):
                break
            time.sleep(1.2)
            continue
        # An asynchronous release sheet can intercept a tap. Only retry on two
        # complete, identical welcome pages. No taps after seeing the check.
        details = welcome_data(lines, title)
        if entered or not details:
            previous = None
            time.sleep(0.7)
            continue
        if not selected(nodes, title):
            require(selections < 3, "iDroid did not select the requested row")
            tap_welcome(call, nodes, title)
            selections += 1
            previous = None
            time.sleep(1.5)
            continue
        label = [n.get("bounds") for n in nodes if n.get("text") == "Start" and n.get("enabled") == "true"]
        snapshot = (lines, label)
        if not label or previous != snapshot:
            previous = snapshot
            continue
        require(starts < 2, "Start was not accepted on the iDroid welcome page")
        tap_welcome(call, nodes, "Start")
        starts += 1
        previous = None
        download = details
        time.sleep(2.2)
    else:
        raise RuntimeError("iDroid did not reach a stable check page")
    low = any("at least 6 GB" in line for line in lines)
    space = re.search(r"([\d.]+ GB) are needed", " ".join(lines))
    drew = "The GPU can draw for " + title + "." in lines
    refused = any("GPU check could not finish" in line for line in lines)
    require(sum((low, drew, refused)) == 1, "unknown preflight outcome")
    route = plan.route(sample, {k: "verified" for k in assets.CATALOG}, title.lower())
    memory = next(row for row in route["checks"] if row["label"] == "系统可见内存")
    require(low == (memory["level"] == "stop"), "RAM verdict differs")
    if refused:
        require("可能无法" in plan.graphics(sample)["body"], "graphics verdict differs")
    return {
        "selected": title,
        "version": "27.2.1",
        "download": download,
        "space": space[1] if space else None,
        "last_tap": "Start",
        "status": "low-memory" if low else ("draw" if drew else "gpu-incomplete"),
    }


@contextmanager
def system_image(vm, image):
    """Pass -sysdir through the original, pinned emulator launcher, scoped to this guest."""
    if image is None:
        yield
        return
    image = image.resolve(strict=True)
    props = (image / "source.properties").read_text().splitlines()
    require(
        {
            "AndroidVersion.ApiLevel=37.2",
            "SystemImage.Abi=arm64-v8a",
            "SystemImage.TagId=google_apis,page_size_16kb",
            "Pkg.Revision=8",
        }.issubset(props),
        "expected the Android 37.2 ARM64 16 KiB image (revision 8)",
    )
    with tempfile.TemporaryDirectory(dir=vm.RUNS) as temp:
        launcher = Path(temp) / "emulator-16k"
        with os.fdopen(os.open(launcher, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o700), "w") as script:
            script.write(f'#!/bin/sh\nexec {shlex.quote(str(vm.EMU))} "$@" -sysdir {shlex.quote(str(image))}\n')
        with patch.object(vm, "EMU", launcher):
            yield


def exercise(cache, profile, title, folder, image=None):
    require(__debug__, "enable assertions for phase2")
    sys.path[:0] = [str(ROOT / "idroid/phase2"), str(ROOT / "comparison")]
    import android_vm
    from switcher_avd import outcome

    gpu = "host" if profile == "host" else "swiftshader"
    session = android_vm.session(driver=gpu, ram_mib=3072 if profile == "low-memory" else 8192)
    with system_image(android_vm, image), session as (call, info):
        target, check, port = ephemeral_target(call)
        sample = target.scan()
        require(
            sample["page_size"] == info["page_bytes"] == (16384 if image else 4096),
            "unexpected guest page size",
        )
        require(sample["emulator"] is True and sample["owner"] is True, "expected AOSP owner")
        require(sample["gpu"] and sample["abi"] == "arm64-v8a", "missing ARM64 Vulkan probe")
        portable_probe(folder, port, sample)
        print("Portable scan OK", flush=True)
        results = {
            "device": {k: info[k] for k in ("abi", "api", "page_bytes", "variant", "renderer", "ram_mib")},
            "portable_scan": True,
            "packages": {},
        }
        for key in ("idroid", "switcher"):
            check()
            try:
                install.install(target, cache, key, True)
            except Problem as exc:
                require("yingtian" in str(exc), "wrong retail gate")
            else:
                raise RuntimeError("retail flow accepted a virtual machine")
            payload = assets.read(cache, key)
            check()
            state = install.fresh_install(target, key, payload)
            require(install.install(target, cache, key, True)["state"] == "already-installed", "repeat action")
            rc, _ = target.shell(
                f"cmd package install -R --user 0 -S {len(payload)}", payload=payload, timeout=150
            )
            require(rc != 0 and target.package(key) == "exact", "replacement must fail")
            call(["shell", "am start -W -n " + assets.CATALOG[key]["package"] + "/.MainActivity"], limit=65)
            if key == "idroid":
                results["preflight"] = preflight(call, title, sample)
                ui = "welcome-with-both-choices"
                print("Device check", results["preflight"]["status"], flush=True)
            else:
                require(outcome(call)[0]["rejected"], "missing no-privilege screen")
                ui = "switch-refused"
            results["packages"][key] = {
                "sha256": assets.CATALOG[key]["sha256"],
                "install": state,
                "retail_gate": True,
                "repeat_skipped": True,
                "replace_refused": True,
                "screen": ui,
            }
            print(key, ui, flush=True)
        results["backup"] = exercise_backup(target, check)
        latest = target.scan()
        comparison = plan.compare(sample, latest)
        require(
            comparison["services"] and sorted(comparison["packages"]) == ["idroid", "switcher"],
            "application states or service probe changed",
        )
        require(
            latest["display_size"] == "900x1440"
            and latest["wifi_enabled"] is not None
            and latest["battery_percent"] is not None
            and latest["battery_deci_c"] is not None,
            "missing status",
        )
        results["rescan"] = {
            "services": True,
            "after_install": sorted(comparison["packages"]),
            "display": True,
            "wifi_switch": True,
            "battery": True,
        }
        check()
        return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=assets.DEFAULT_CACHE)
    parser.add_argument("--profile", choices=("host", "swiftshader", "low-memory"), default="swiftshader")
    parser.add_argument("--guest", choices=("macOS", "iPadOS"), default="iPadOS")
    parser.add_argument("--image-16k", type=Path, help="Android 37.2 google_apis_ps16k ARM64 image directory")
    args = parser.parse_args()
    dest = ROOT / ".work/results"
    dest.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="deploy-android-", dir=dest))
    print("Run directory", folder, flush=True)
    report = exercise(args.cache, args.profile, args.guest, folder, args.image_16k)
    from deploy.lab.verify import android

    android(report, args.profile, args.guest, 16384 if args.image_16k else 4096)
    publish(folder / "android.json", json_text(report))
    print(json_text(report))


if __name__ == "__main__":
    main()
