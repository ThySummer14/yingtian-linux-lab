"""Guest entry point for both Mesa builds. No Android services or GPU passthrough."""

import io
import json
import re
import subprocess
import tarfile
from pathlib import Path

import gfx
from clockcheck import guard, require
from route import session_prefix, stable_link

BOOM = Path("/lab/boom")
PACKAGES = Path("/lab/mobile")
PROFILE = ["bash", "-c", '. /lab/boom/o3-venus.sh; exec "$@"', "login"]
WATCH = (
    "VK_DRIVER_FILES",
    "VK_ICD_FILENAMES",
    "VTEST_SOCKET_NAME",
    "GALLIUM_DRIVER",
    "MESA_LOADER_DRIVER_OVERRIDE",
    "MESA_NO_ERROR",
    "VN_PERF",
    "ZINK_DEBUG",
    "HYPRLAND_EGL_NO_MODIFIERS",
    "AQ_NO_MODIFIERS",
)
HELPERS = ("o3-do-suspend", "o3-backlight-rearm")


def environment(prefix, inherited=None):
    data = gfx.execute([*prefix, "env"], inherited or {}).stdout
    return {k: v for k, _, v in (row.partition("=") for row in data.splitlines()) if k in WATCH}


def monitor_metadata():
    # Two independent header versions. No package scripts, display or EDID passthrough.
    result = {}
    for major in (3, 4):
        (deb,) = (PACKAGES / "headers").glob(f"libdisplay-info-dev_0.{major}*.deb")
        data = subprocess.check_output(["bsdtar", "-xOf", deb, "data.tar.xz"])
        include = Path(f"/run/api{major}")
        folder = include / "libdisplay-info"
        folder.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for m in archive:
                if m.isfile() and "/include/libdisplay-info/" in m.name and m.name.endswith(".h"):
                    (folder / Path(m.name).name).write_bytes(archive.extractfile(m).read())
        binary = include / "monitor"
        dso = "/run/abi3/libdisplay-info.so.3" if major == 3 else "/usr/lib/libdisplay-info.so.4"
        subprocess.run(
            ["gcc", "-O2", "-Wall", "-Werror", "-I", include, "/lab/guest/monitor.c", dso, "-o", binary],
            check=True,
            timeout=20,
        )
        for name, env in [("v3", {"LD_LIBRARY_PATH": "/run/abi3"}), ("link", {})] if major == 3 else [("v4", {})]:
            result[name] = gfx.execute([str(binary)], env).stdout.splitlines()
    return result


def linkage(routes, cpu):
    library = "/usr/lib/libvulkan_virtio.so"
    needed = subprocess.check_output(["readelf", "-d", library], text=True)
    (soname,) = re.findall(r"\[(libdisplay-info\.so\.\d+)\]", needed)

    def probe(prefix):
        load = gfx.execute([*prefix, "ldd", "-r", library], {}, strict=False)
        info = gfx.execute([*prefix, "vulkaninfo", "--summary"], {}, strict=False)
        output = load.stdout + load.stderr
        return {
            "unresolved": sorted(set(re.findall(r"(\S+) => not found", output))),
            "missing_symbols": sorted(set(re.findall(r"undefined symbol: (\S+)", output))),
            "vulkan_exit": info.returncode,
            "driver_venus": "venus" in info.stdout.lower(),
        }

    old = Path("/usr/lib/libdisplay-info.so.3")
    require(not old.exists() and not old.is_symlink(), "Unexpected compatibility link")
    result = {"requires": soname, "original": probe(routes["boom"])}
    if (PACKAGES / "control").is_dir():
        # Extract just the v3 DSO into a new directory, without installing the Debian package.
        (deb,) = (PACKAGES / "control").glob("*.deb")
        data = subprocess.check_output(["bsdtar", "-xOf", deb, "data.tar.xz"])
        folder = Path("/run/abi3")
        folder.mkdir()
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            (lib,) = [m for m in archive if m.isfile() and Path(m.name).name == "libdisplay-info.so.0.3.0"]
            (folder / old.name).write_bytes(archive.extractfile(lib).read())
        scoped = ["env", "LD_LIBRARY_PATH=" + str(folder)]
        result["native_v3"] = probe(scoped + routes["boom"])
        result["native_v3_frames"] = {k: gfx.draw({}, scoped + prefix + cpu) for k, prefix in routes.items()}
        stable_link()
        result["project_link"] = probe(routes["boom"])
        result["metadata"] = monitor_metadata()
    return result


def driver_probe():
    gfx.setup(Path("/source"))
    boom = session_prefix()
    routes = {"dhh": gfx.TARGET, "boom": boom}
    result = {
        "login_without_socket": environment(PROFILE),
        "panvk_selection_only": environment(
            ["bash", str(BOOM / "panvk-run")], {"VN_PERF": "inherited", **gfx.VTEST}
        ),
        "android_server_interpreter": gfx.android_interpreter(),
    }
    cpu = ["env", "LIBGL_ALWAYS_SOFTWARE=1"]
    with gfx.service():
        gfx.install_clients()
        result["linkage"] = linkage(routes, cpu)
        result["login_with_socket"] = environment(PROFILE)
        for name, prefix in routes.items():
            result[name] = {
                "env": environment(prefix),
                "vulkan": gfx.vulkan({}, prefix),
                "default": gfx.draw({}, prefix, reject=True),
                "with_cpu": gfx.draw({}, [*prefix, *cpu]),
            }
    for name, prefix in routes.items():
        result[name]["disconnected"] = gfx.draw({}, [*prefix, *cpu], reject=True)
    with gfx.service():
        for name, prefix in routes.items():
            result[name]["fresh_client"] = gfx.draw({}, [*prefix, *cpu])
    return result


def package_list():
    matches = {}
    for file in sorted((PACKAGES / "inspect").glob("*.pkg.tar.zst")):
        listing = subprocess.check_output(["bsdtar", "-tf", file], text=True, timeout=20).splitlines()
        matches[file.name] = {
            "entries": len(listing),
            "input_rules": [x for x in listing if x.endswith((".quirks", ".hwdb"))],
            "helpers": [x for x in listing if x.rsplit("/", 1)[-1] in HELPERS],
        }
    return matches


def check_index():
    # Only a cached, hash-pinned optional snapshot is accepted here.
    snapshot = PACKAGES / "omarchy.files"
    if not snapshot.is_file():
        return None
    proc = subprocess.run(
        ["bsdtar", "-xOf", snapshot, "*/files"], capture_output=True, text=True, check=True, timeout=20
    )
    lines = proc.stdout.splitlines()
    return {"packages": lines.count("%FILES%"), "helpers": [x for x in lines if x.rsplit("/", 1)[-1] in HELPERS]}


def main():
    guard(("shared",))
    stable = (PACKAGES / "inspect").is_dir()
    result = {"mesa_inputs": [p.name for p in sorted((PACKAGES / "omarchy").glob("*"))]}
    if stable:
        result["packages"] = package_list()
        index = check_index()
        if index is not None:
            result["index"] = index
    print("driver_probe", flush=True)
    result["gpu"] = driver_probe()
    if stable:
        import accessories
        import build_checks
        import gestures
        import network
        import power
        import switching

        for test in (power, switching, network, gestures, build_checks, accessories):
            print(test.__name__, flush=True)
            result[test.__name__] = test.run()
    Path("/out/mobile.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
