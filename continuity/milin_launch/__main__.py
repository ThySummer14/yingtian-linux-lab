"""Reconstruct the fixed MilinOS Blender launcher as inert text, without running any package code."""

import argparse
import re
import shlex
import struct
import sys
import tarfile
import zipfile
from pathlib import Path

from deploy import milin
from deploy.common import Problem, json_text, publish, read_json, require

from .archive import BASE, CUSTOM, DISTRO, PINS, inspect_support, inspect_system, sha, source_evidence

SAVED = Path(__file__).with_name("observed.json")
REFERENCE = "d9f656f49da2917d92a86263002b9bbdedf8d89fdb85815025f52b8e58769fc3"
TEMPLATE = "root/blender-zcwin.sh"


def anchors(text, *patterns):
    require(all(p in text for p in patterns), "Expected launch or media statement is missing")


def heredoc(text, tag):
    opening = "<<'" + tag + "'\n"
    end = "\n" + tag + "\n"
    require(text.count(opening) == 1 and text.count(end) == 1, "Changed template")
    return text.split(opening)[1].split(end)[0] + "\n"


def update_session(original, update):
    """Replay only the two literal insertions selected for this exact factory session."""
    anchors(update, sha(original.encode()) + ") from=11 ;;", "head -n 10 session.sh", "tail -n 1 session.sh")
    lines = original.splitlines(keepends=True)
    merged = (
        "".join(lines[:10])
        + heredoc(update, "MILIN_DRM")
        + "".join(lines[10:-1])
        + heredoc(update, "MILIN_KWIN")
        + lines[-1]
    )
    anchors(update, "target=" + sha(merged.encode()) + "\n")
    return merged


def launcher(session, template):
    """Python equivalents of the substitutions in session.sh, including its live-mode header."""
    anchors(
        session,
        "/root/blender-zcwin.sh | sed",
        "s/ --python .*//g",
        "s/ --factory-startup / /",
        'ANLAND_EXTENT="$mode" ANLAND_WSI_DIAG=1',
        "cat /run/blender >> /run/blender.header",
        "mv /run/blender.header /run/blender",
        "/var/lib/milin-trial/desktop.sh",
    )
    header = heredoc(session, "BLENDER_MODE")
    anchors(header, 'output["name"]=="anland-1"', 'output["currentModeId"]', "ui_scale = 1.4")
    start = template.index("exec /usr/bin/env -i ")
    tail = re.sub(r" --python .*", "", template[start:])
    tail = tail.replace("HOME=/root", "HOME=/home/milin").replace("/run/user/0", "/run/user/70001")
    tail = tail.replace("ANLAND_ZEROCOPY=1", 'ANLAND_EXTENT="$mode" ANLAND_WSI_DIAG=1 ANLAND_ZEROCOPY=1')
    tail = tail.replace(" --factory-startup ", " ").replace('"$@"', '"${language[@]}" "$@"')
    tail = tail.replace("--window-geometry 0 0 3408 2272", '"${geometry[@]}"')
    argv = shlex.split(tail.replace("\\\n", " "))
    launch = argv.index("/" + CUSTOM)
    env = dict(s.split("=", 1) for s in argv[3:launch])
    require(
        argv[launch + 1 :] == ["--gpu-backend", "vulkan", "${geometry[@]}", "${language[@]}", "$@"],
        "Unexpected custom backend",
    )
    require(
        not {"DISPLAY", "GALLIUM_DRIVER", "VKBRIDGE_SOCKET", "VK_ICD_FILENAMES", "VK_DRIVER_FILES"}
        & env.keys(),
        "Unexpected X11 or bridge setting",
    )
    require(
        env["LD_LIBRARY_PATH"].split(":")[0] == "/root/shimdir" and env["WAYLAND_DISPLAY"] == "wayland-0",
        "Unexpected display or library route",
    )
    keys = (
        "ANLAND_EXTENT",
        "ANLAND_WSI_DIAG",
        "ANLAND_ZEROCOPY",
        "ANLAND_WSI",
        "ANLAND_VK_DISPATCH_SELF",
        "HYBRIS_PROP_ro.hardware.vulkan",
        "HYBRIS_PROP_ro.hardware.egl",
        "HYBRIS_PROP_ro.board.platform",
    )
    return {
        "sha256": sha((header + tail).encode()),
        "binary": CUSTOM,
        "api": "vulkan",
        "display": "wayland",
        "requested": {k: env[k] for k in keys},
        "hybris_properties": sum(k.startswith("HYBRIS_PROP_") for k in env),
        "modes": modes(header),
    }


def modes(header):
    full = re.search(r"^ +([0-9x|]+)\) geometry=\(--window-fullscreen\) ;;$", header, re.MULTILINE)
    other = re.search(
        r"^ +\*\) mode=(\d+)x(\d+); geometry=\(--window-geometry 0 0 \1 \2 --window-maximized\) ;;$",
        header,
        re.MULTILINE,
    )
    require(full and other, "Unrecognized fullscreen or fallback geometry")
    return {"fullscreen": full[1].split("|"), "other_maximized": other[1] + "x" + other[2]}


def route(items, update):
    session = items[BASE + "session.sh"].decode()
    check = items[BASE + "check.sh"].decode()
    template = items[TEMPLATE].decode()
    primary = launcher(session, template)
    patched = update_session(session, update)
    require(primary == launcher(patched, template), "Session update changed launcher")
    anchors(check, next(line for line in session.splitlines() if "/root/blender-zcwin.sh | sed" in line))
    require("BLENDER_MODE" not in check, "Check script now generates a full launcher")
    anchors(items[BASE + "desktop.sh"].decode(), "for f in blender;do", "Exec=/bin/bash /run/$f")
    anchors(items["usr/share/applications/blender.desktop"].decode(), "Exec=/usr/local/bin/blender-safe")
    safe = items["usr/local/bin/blender-safe"].decode()
    short = items["usr/local/bin/blender"].decode()
    for text in (safe, short):
        anchors(
            text, "VK_ICD_FILENAMES=/usr/local/share/vkbridge/droidbridge_icd.json", "GALLIUM_DRIVER=zink"
        )
    anchors(
        safe, "XDG_SESSION_TYPE=x11", "unset WAYLAND_DISPLAY", "exec /usr/bin/blender --gpu-backend vulkan"
    )
    anchors(short, 'exec /usr/bin/blender "$@"')
    return {
        "runtime": primary,
        "session_sha256": sha(session.encode()),
        "updated_sha256": sha(patched.encode()),
        "menu_unchanged_after_update": True,
        "system_icon_backend": "vulkan",
        "path_wrapper_backend": None,
    }


def metric(script):
    steps = [
        "t0 = time.time()",
        "s.sendall(data)",
        "sent += 1",
        "s.close()",
        "dt = time.time() - t0",
        "sent/dt",
    ]
    positions = [script.find(mark) for mark in steps]
    require(
        positions[0] >= 0 and positions == sorted(positions) and ".recv" not in script, "Review sender metric"
    )
    anchors(script, "YUV420P", "sys.stdin.buffer.read(size)")
    return "raw_frames_sent_per_second"


def audit(folder):
    require(milin.verify(folder)["complete"], "Expected the pinned four MilinOS release inputs")
    sources = source_evidence(folder)
    consumer = inspect_support(folder)
    items, binaries, flags, apks = inspect_system(folder)
    with zipfile.ZipFile(folder / milin.CONSOLE) as apk:
        routes = route(items, apk.read("assets/session-update.sh").decode())
    for package, ver in sources["versions"].items():
        entry = next(
            d
            for d in items["var/lib/dpkg/status"].decode().split("\n\n")
            if d.startswith("Package: " + package + "\n")
        )
        anchors(entry, "Architecture: arm64", "Status: install ok installed", "Version: " + ver)
    require(binaries[CUSTOM]["sha256"] != binaries[DISTRO]["sha256"], "Separate binaries expected")
    return {
        "schema": 1,
        "rootfs_sha256": milin.ROOTFS,
        "support_sha256": milin.FILES[milin.SUPPORT][1],
        "console_sha256": milin.FILES[milin.CONSOLE][1],
        "supplements": PINS,
        "routes": routes,
        "binaries": binaries,
        "literal_markers": flags,
        "apks_in_rootfs": apks,
        "consumer": consumer,
        "source": sources,
        "milin_enc_metric": metric(items["usr/local/bin/milin-enc"].decode()),
        "measured_fps": None,
    }


def verify(report):
    require(sha(json_text(report).encode()) == REFERENCE, "Record differs from the release comparison")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--release", type=Path, help="inspect a local folder of fixed release assets")
    group.add_argument("--verify", type=Path, help="check an existing result only")
    p.add_argument("--output", type=Path, help="save a fresh report to a new file")
    args = p.parse_args()
    if args.output and not args.release:
        p.error("--output requires --release")
    data = audit(args.release) if args.release else read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    print("已重新核对发布文件" if args.release else "已核对离线记录，未读取发布包")
    print("菜单指定 Blender 专用 Vulkan 启动器。未运行上游代码，未实测零拷贝、硬件编解码或帧率。")


if __name__ == "__main__":
    try:
        main()
    except (
        Problem,
        OSError,
        ValueError,
        KeyError,
        StopIteration,
        struct.error,
        zipfile.BadZipFile,
        tarfile.TarError,
    ):
        sys.exit("文件、版本或实验记录不匹配，未生成结果。")
