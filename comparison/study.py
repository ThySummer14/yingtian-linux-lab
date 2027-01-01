"""Rebuild the BoomJY vs Omarchy tests in isolated, diskless aarch64 guests."""

import argparse
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / "vm"), str(ROOT)]
from build import LOCK, REFRESH, WORK, arch_mirrors, check, sha256
from experiment import guest_archive, pack
from run import acceleration, blank_file, boot

from mobile.trial import collect, dependencies, kernel

PIN = json.loads((HERE / "inputs.json").read_text())
CACHE = WORK / "compare"
BIN = "prebuilt/rootfs/usr/local/bin/"
FILES = (
    [
        "scripts/" + name
        for name in (
            "build-rootfs-inner.sh",
            "o3-drm-session",
            "o3-native",
            "o3-exit",
            "o3-venus.sh",
            "o3-powerd",
            "o3-lid-watch",
            "o3-screen-toggle",
            "o3-hypr-launch",
            "powerprofilesctl",
            "o3-auto-brightness",
            "omarchy-brightness-display",
        )
    ]
    + [
        BIN + name
        for name in (
            "panvk-run",
            "panvk-linux-steam",
            "venus-rt-run",
            "o3-suspend",
            "systemctl",
            "loginctl",
            "o3-game-boost",
        )
    ]
    + [
        "prebuilt/rootfs/usr/local/lib/o3-tablet/touch-gestures.py",
        "prebuilt/rootfs/usr/local/lib/o3-aq-drm-shim.c",
        "prebuilt/rootfs/usr/local/lib/o3-nopressure.c",
        "bridges/osk/o3_vkbd.c",
        "bridges/osk/virtual-keyboard-unstable-v1.xml",
        "bridges/camera/o3_pw_camera.c",
        "bridges/camera/o3_gaze_detect.c",
        "bridges/gaming/o3_sysvipc_shim.c",
        "bridges/gaming/o3_panvk_dxvk_compat.c",
        "bridges/gaming/o3_vk_divisor_compat.c",
    ]
)
LAUNCH = ["monitors.lua", "input.lua", "looknfeel.lua", "bindings.lua"]
FILES += ["scripts/hypr/" + name for name in LAUNCH]
HELPERS = ("o3-do-suspend", "o3-backlight-rearm")


def release_file(name, item, fetch):
    path = CACHE / name
    if fetch and "asset_id" in item and not (path.exists() or path.is_symlink()):
        CACHE.mkdir(parents=True, exist_ok=True)
        api = f"https://api.github.com/repos/{PIN['repository']}/releases/assets/{item['asset_id']}"
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            candidate = Path(tmp) / name
            rc = subprocess.call(
                [
                    "curl",
                    "-q",
                    "-fsSL",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "--max-time",
                    "180",
                    "--connect-timeout",
                    "15",
                    "-H",
                    "Accept: application/octet-stream",
                    "-o",
                    candidate,
                    api,
                ]
            )
            if rc == 0 and sha256(candidate) == item["sha256"] and not path.exists():
                candidate.replace(path)
    check((path, item["sha256"], [item["url"]]), fetch)


def artifacts(fetch):
    for name, item in PIN["archives"].items():
        release_file(name, item, fetch)
    check(
        (
            WORK / "src/omarchy.tar.gz",
            LOCK["omarchy"]["sha256"],
            ["https://codeload.github.com/omacom/omarchy/tar.gz/" + LOCK["omarchy"]["commit"]],
        ),
        fetch,
    )


def release(output):
    """Compare the pinned public downloads in memory. Never extract an archive path."""
    output.mkdir()
    with tarfile.open(CACHE / "source.tgz") as t, zipfile.ZipFile(CACHE / "release.zip") as z:
        source = {m.name.split("/", 1)[1]: m for m in t if m.isfile()}
        dist = {m.filename.split("/", 1)[1]: m for m in z.infolist() if not m.is_dir()}
        if (
            source.keys() != dist.keys()
            or len(dist) != sum(not x.is_dir() for x in z.infolist())
            or len(source) != sum(m.isfile() for m in t)
        ):
            raise ValueError("Source and release inventory differ")
        endings, nested, refs, hits = [], {}, [], []
        for name in sorted(source):
            raw = t.extractfile(source[name]).read()
            packaged = z.read(dist[name])
            if raw != packaged:
                if raw.replace(b"\r\n", b"\n") != packaged.replace(b"\r\n", b"\n"):
                    raise ValueError("Release changed " + name)
                endings.append(name)
            if name in FILES:
                (output / Path(name).name).write_bytes(packaged)
            if Path(name).name in HELPERS:
                hits.append(name)
            if any(tool.encode() in packaged for tool in HELPERS):
                refs.append(name)
            if name.endswith((".tar.gz", ".tgz")):
                with tarfile.open(fileobj=io.BytesIO(packaged)) as nested_tar:
                    nested[name] = len(nested_tar.getmembers())
                    hits.extend(m.name for m in nested_tar if Path(m.name).name in HELPERS)
        if len(list(output.iterdir())) != len(FILES):
            raise ValueError("Unexpected selection")
        return {
            "files": len(source),
            "identical": len(source) - len(endings),
            "only_line_endings": endings,
            "nested": nested,
            "helper_filenames": hits,
            "references": refs,
            "guest_sources": {p.name: sha256(p) for p in sorted(output.iterdir())},
        }


def packages(track, fetch):
    for item, group in dependencies("graphics", "shared"):
        if group == "omarchy" and track == "stable":
            continue
        check(item, fetch)
        yield item[0], group, item[1]
    if track == "stable":
        item = PIN["control"]
        path = CACHE / item["filename"]
        check((path, item["sha256"], [item["url"]]), fetch)
        yield path, "control", item["sha256"]
        for name, digest in PIN["libpipewire"].items():
            path = CACHE / Path(name).name
            check((path, digest, arch_mirrors(name)), fetch)
            yield path, "arch_graphics", digest
        for name, digest in PIN["headers"].items():
            path = CACHE / name
            check((path, digest, [item["url"].rsplit("/", 1)[0] + "/" + name]), fetch)
            yield path, "headers", digest
        for name, digest in PIN["stable"].items():
            path = CACHE / name
            if name.startswith("virglrenderer") and (WORK / "addons" / name).is_file():
                path = WORK / "addons" / name
            check(
                (
                    path,
                    digest,
                    ["https://pkgs.omarchy." + tld + "/stable/aarch64/" + name for tld in ("org", "cn")],
                ),
                fetch,
            )
            yield path, "inspect" if name.startswith("omarchy-") else "omarchy", digest


def execute(folder, inputs, phase):
    image, metadata, _ = kernel(True)
    blank_file(folder / "home.img", 1)
    print("Booting", folder.name, flush=True)
    boot(
        folder,
        phase,
        acceleration(),
        240,
        image_dir=image,
        output_mib=16,
        panel=phase == "resume",
        gpu_no_reset=True,
    )
    result = collect(folder, phase)
    (folder / "manifest.json").write_text(
        json.dumps({"inputs": inputs, "artifacts": metadata}, indent=2, sort_keys=True) + "\n"
    )
    (folder / "input.tar").unlink()
    return result


def run(folder, sources, track, fetch, index):
    folder.mkdir()
    with guest_archive(folder) as (_, add, inputs):
        for name in ("start.sh", "write-report.sh", "clockcheck.py", "share.c", "pixels.c"):
            add(ROOT / "mobile" / name, "guest/" + name)
        add(ROOT / "mobile/graphics.py", "guest/gfx.py")
        add(HERE / "guest/compare.py", "guest/graphics.py")
        for name in ("monitor.c", "peripheral.c"):
            add(HERE / "guest" / name, "guest/" + name)
        add(HERE / "witness.py", "guest/witness.py")
        add(ROOT / "touch/inputs.py", "guest/inputs.py")
        add(ROOT / "vm/guest/init", "guest/init")
        add(WORK / "src/omarchy.tar.gz", "omarchy.tar.gz", LOCK["omarchy"]["sha256"])
        add(ROOT / "third_party/omarchy/after.py.txt", "guest/followup.py")
        for p in sorted((HERE / "guest").glob("*.py")):
            if p.name != "compare.py":
                add(p, "guest/" + p.name)
        for p in sorted(sources.iterdir()):
            add(p, "boom/" + p.name)
        for p, group, digest in packages(track, fetch):
            add(p, "mobile/" + group + "/" + p.name, digest)
        if index and track == "stable":
            add(CACHE / "omarchy.files", "mobile/omarchy.files", PIN["index_sha256"])
    return execute(folder, inputs, "shared")


def desktop(folder, sources, track, fetch, *, harness=None):
    folder.mkdir()

    def supplement(add):
        for name in (
            "clockcheck.py",
            "write-report.sh",
            "sleep-init.sh",
            "sleep_trial.py",
            "backlight.py",
            "pixels.c",
            "share.c",
            "graphics.py",
            "present.c",
            "presentation.py",
        ):
            add(ROOT / "mobile" / name, "guest/" + name)
        add(ROOT / "mobile/combined.py", "guest/desktop_baseline.py")
        if harness is None:
            add(HERE / "guest/hybrid.py", "guest/combined.py")
        else:
            add(HERE / "guest/hybrid.py", "guest/hybrid.py")
            harness(add)
        add(HERE / "guest/route.py", "guest/route.py")
        add(HERE / "witness.py", "guest/witness.py")
        add(HERE / "guest/launch.py", "guest/launch.py")
        for name in (
            "o3-drm-session",
            "build-rootfs-inner.sh",
            "o3-hypr-launch",
            "o3-nopressure.c",
            "o3-aq-drm-shim.c",
            *LAUNCH,
        ):
            add(sources / name, "boom/" + name)
        for item, group in dependencies("combined", "combined"):
            if group == "arch_power":
                check(item, fetch)
                add(item[0], "mobile/" + group + "/" + item[0].name, item[1])
        for p, group, digest in packages(track, fetch):
            if group in ("arch_graphics", "omarchy") and not p.name.startswith("libpipewire"):
                add(p, "mobile/" + group + "/" + p.name, digest)

    return execute(folder, pack(folder, "session", supplement), "resume")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="download missing locked inputs")
    parser.add_argument("--index", action="store_true", help="also check the exact cached stable file list")
    parser.add_argument("--desktop", action="store_true", help="also boot the window and suspend comparison")
    parser.add_argument("--only", choices=["stable", "edge", "archives"])
    args = parser.parse_args()
    dest = WORK / "results"
    dest.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="comparison-", dir=dest))
    print(folder, flush=True)
    artifacts(args.fetch)
    sources = folder / "selected"
    report = {
        "boom": PIN["commit"],
        "dhh": LOCK["omarchy"]["commit"],
        "followup": REFRESH["commit"],
        "target": "QEMU aarch64 virt, CPU Vulkan",
        "archive": release(sources),
        "tracks": {},
    }
    if args.only != "archives":
        for name in (args.only,) if args.only else ("stable", "edge"):
            report["tracks"][name] = run(folder / name, sources, name, args.fetch, args.index)
            if args.desktop:
                report["tracks"][name]["desktop"] = desktop(folder / (name + "-desktop"), sources, name, args.fetch)
    result = folder / "comparison.json"
    result.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    print("Recorded", result)


if __name__ == "__main__":
    main()
