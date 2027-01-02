"""Compile the pinned iDroid display sender and receiver against Android NDK headers."""

import os
import subprocess
from pathlib import Path

from continuity.graphics.build import NDK_REV
from continuity.reims.inputs import HEADERS, _read, prepare
from deploy.common import require

HERE = Path(__file__).resolve().parent
REV = "416b5ad430f1c04372f9f898c2e93a744d14bb53"
FILES = {
    "kernel/display_link.h",
    "kernel/gpu_link.h",
    "gpu/host/display_out.hpp",
    "gpu/host/display_gate.hpp",
    "gpu/host/display_pace.hpp",
    "gpu/host/display_socket.hpp",
    "gpu/host/swap_images.hpp",
    "app/jni/display.c",
}


def sender(lines):
    # Exercise exactly one control message without starting the app/relay process or a link thread.
    require(lines[55] == "class DisplayOut {" and "DisplayPacket p;" in lines[811], "display source drift")
    control = "\n".join(lines[811:930])
    hook = "friend struct Lab;\nvoid one_control(int socket_fd) { do {\n" + control + "\n} while (false); }"
    return "\n".join([*lines[:56], hook, *lines[56:]])


def receiver(lines):
    # Packet parsing, native handle cache, frame lookup and cleanup from app/jni/display.c.
    # No color/time sideband or SurfaceControl. Stop at the frame handed to the compositor.
    def take(first, last):
        return "\n".join(lines[first - 1 : last])

    return "\n".join(
        [
            take(46, 51),
            take(109, 109),
            take(1170, 1175),
            "static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;",
            "static int registrations = 0;",
            "Frame receive(int fd) {",
            take(1205, 1235),
            take(1247, 1275),
            "++registrations;",
            take(1280, 1284),
            take(1309, 1312),
            "pthread_mutex_unlock(&g_lock);",
            "if (b) return {b->buffer, b->width, b->height, p.c, fence};",
            "}",
            "if (p.magic != kDisplayBuffer && fence >= 0) close(fence);",
            "if (p.magic != kDisplayBuffer) break;",
            "} return {}; }",
        ]
    )


def build(sources, ndk, work):
    require(HEADERS["archives"]["idroid.tar.gz"]["commit"] == REV, "unexpected iDroid revision")
    require(
        "Pkg.Revision = " + NDK_REV in (ndk / "source.properties").read_text().splitlines(),
        "expected NDK r30",
    )
    prepare(sources, work / "reims")
    files = _read(sources / "idroid.tar.gz", FILES.__contains__)
    require(files.keys() == FILES, "missing display sources")
    for path, data in files.items():
        name = Path(path).name
        if name == "display_out.hpp":
            data = sender(data.decode().splitlines()).encode()
        elif name == "display.c":
            name, data = "receiver.inc", receiver(data.decode().splitlines()).encode()
        (work / name).write_bytes(data)
    binary = work / "present"
    subprocess.run(
        [
            ndk.resolve() / "toolchains/llvm/prebuilt/darwin-x86_64/bin/clang++",
            "--target=aarch64-linux-android30",
            "-std=c++17",
            "-O2",
            "-static-libstdc++",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wno-missing-field-initializers",
            "-I.",
            "-Ireims/crates/reims-vgpu-c/include",
            HERE / "probe.cpp",
            "-landroid",
            "-lnativewindow",
            "-lmediandk",
            "-lEGL",
            "-lGLESv3",
            "-ldl",
            "-o",
            binary,
        ],
        check=True,
        cwd=work,
        timeout=90,
        env={"PATH": os.environ["PATH"], "TMPDIR": str(work), "LC_ALL": "C"},
    )
    return binary
