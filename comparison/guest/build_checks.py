"""Compile selected Linux-side components and inspect the linked ELF headers, without launching them."""

import re
import subprocess
from pathlib import Path

from clockcheck import guard, require
from common import BOOM, command

LIBRARIES = ("o3-aq-drm-shim", "o3-nopressure", "o3_panvk_dxvk_compat", "o3_vk_divisor_compat", "o3_sysvipc_shim")


def parse_scripts():
    checked = {"python": [], "bash": []}
    for source in sorted(BOOM.iterdir()):
        if source.suffix in (".c", ".xml", ".lua"):
            continue
        text = source.read_text()
        if "python" in text.splitlines()[0] or source.suffix == ".py":
            compile(text, source.name, "exec")
            checked["python"].append(source.name)
        else:
            command("bash", "-n", source)
            checked["bash"].append(source.name)
    return checked


def run():
    guard(("shared",))
    folder = Path("/run/linux-build")
    folder.mkdir()
    protocol = "virtual-keyboard-unstable-v1"
    generated = folder / (protocol + ".c")
    for mode, output in (
        ("private-code", generated),
        ("client-header", folder / (protocol + "-client-protocol.h")),
    ):
        command("wayland-scanner", mode, BOOM / (protocol + ".xml"), output)
    flags = {name: ["-shared", "-fPIC", "-ldl", "-pthread"] for name in LIBRARIES}
    flags.update(
        o3_vkbd=[generated, "-I", folder, "-lwayland-client", "-lxkbcommon"],
        o3_gaze_detect=["-lm", "-pthread"],
        o3_pw_camera=["-I/usr/include/pipewire-0.3", "-I/usr/include/spa-0.2", "-lpipewire-0.3"],
    )
    report = {"gcc": command("gcc", "-dumpfullversion"), "targets": {}, "syntax": parse_scripts()}
    for name, options in flags.items():
        out = folder / name
        proc = subprocess.run(
            ["gcc", "-O2", "-Wall", "-Wextra", "-Wl,-z,defs", BOOM / (name + ".c"), *options, "-o", out],
            capture_output=True,
            check=False,
            text=True,
            timeout=35,
        )
        if proc.returncode:
            raise RuntimeError(f"{name} linker or compiler error: {proc.stderr[-900:]}")
        header = command("readelf", "-h", out)
        require("AArch64" in header and "ELF64" in header, "Wrong ABI for " + name)
        dynamic = command("readelf", "-d", out)
        report["targets"][name] = {
            "linked": "AArch64",
            "warnings": proc.stderr.count("warning:"),
            "warning_types": sorted(set(re.findall(r"\[(-W[^\]]+)\]", proc.stderr))),
            "libraries": sorted(re.findall(r"Shared library: \[(.*)\]", dynamic)),
        }
    return report
