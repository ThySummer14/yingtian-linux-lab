# SPDX-License-Identifier: GPL-3.0-or-later
"""Link the pinned in-process test service with the existing synthetic Reims client."""

import os
import subprocess
from pathlib import Path

from continuity.reims import build as reims
from deploy.common import file_sha, require

HERE = Path(__file__).resolve().parent
GPUD = "9b5d058b8a629a4d7d87fd621298f72a0f160834a4d33db2289631ebfd60a84e"


def replace(text, start, replacement, end=None):
    require(text.count(start) == 1, f"Unexpected fixture at {start[:32]}")
    i = text.index(start)
    if end is not None:
        require(text.count(end, i) == 1, f"Unexpected fixture end at {end[:32]}")
        return text[:i] + replacement + text[text.index(end, i) :]
    return text.replace(start, replacement)


def server(code, gpud):
    # Only the real IPC greeting needs gpud.cpp. There is one channel, no statistics
    # thread, no graphics fallback and no process-global file descriptor slots.
    greeting = gpud[gpud.index("void\ngpud_tell(") : gpud.index("[[noreturn]] void\ngpud_gles_or_fail(")]
    code = replace(code, 'getenv("DARWIN_GPU")', '"reims"')
    code = replace(code, "bool release_wanted;", "bool release_wanted, stop_releases;")
    code = replace(
        code,
        "return release_wanted; });",
        "return release_wanted || stop_releases; });\n            if (!release_wanted) return nullptr;",
    )
    code = replace(code, "bool irq_pending;", "bool irq_pending, stop_irq;")
    code = replace(
        code,
        "return irq_pending; });",
        "return irq_pending || stop_irq; });\n            if (stop_irq) return nullptr;",
    )
    code = replace(
        code,
        "\tpthread_t t;",
        """
    FLOW_REQUIRE(channels == 1);
    std::thread irq(irq_main, nullptr), releases(release_main, nullptr);
    std::thread channel(channel_main, reinterpret_cast<void *>(intptr_t(flow::channel)));
""",
        '\tsay("GPU device made in ',
    )
    # The original daemon ends with _exit. Join the workers explicitly so Android
    # instrumentation can verify the final release and finish normally.
    code = replace(
        code,
        "\trvg_graphics_device_release(dev);",
        """
    channel.join();
    {
        std::lock_guard<std::mutex> guard(release_mu);
        stop_releases = true;
        release_cv.notify_one();
    }
    releases.join();
    {
        std::lock_guard<std::mutex> guard(irq_mu);
        stop_irq = true;
        irq_cv.notify_one();
    }
    irq.join();
    rvg_graphics_device_release(dev);""",
    )
    code = replace(code, "\tfflush(nullptr);\n\t_exit(0);", "\treturn 0;")
    code += greeting + "\n[[noreturn]] void gpud_gles_or_fail(int) { flow::stop(3, __LINE__); }\n"
    require(code.count("GSI_GPU_GPUD_SETUP_FD") == 2, "Unexpected setup channels")
    return '#define FLOW_UNIT 3\n#include "flow.hpp"\n#include <thread>\n' + code.replace(
        "GSI_GPU_GPUD_SETUP_FD", "flow::setup"
    )


def client(work):
    # Embed only the freshly compiled test library. Never take a path or shader from the app.
    source = reims.HERE
    data = (work / "layers.metallib").read_bytes()
    require(0 < len(data) < 32768 and data.startswith(b"MTLB"), "Invalid test Metal library")
    code = (source / "layers.hpp").read_text()
    code = replace(
        code,
        "    uint8_t data[32768]{}",
        "    static const uint8_t data[] = {"
        + ",".join(map(str, data))
        + "};\n    constexpr size_t n = sizeof data;\n",
        "    RgfxLibraryCreate l{};",
    )
    (work / "layers.hpp").write_text(code)
    (work / "blit.hpp").write_bytes((source / "blit.hpp").read_bytes())
    code = (source / "handshake.cpp").read_text()
    code = replace(code, "static int handoff(", "", "static size_t hello(")
    code = replace(
        code,
        "int main(int argc",
        """
static void send_commands(int *setup, int *channel) {
    composition = flow::width == 320 ? "panel" : flow::width == 3408 ? "panel-wide" : "tall";
    panel = true;
    constexpr bool compact = false;
""",
        "    int regionFd;\n    const auto bytes = hello(",
    )
    code = replace(code, "    int status;\n    check(waitpid(", "", '    printf("success ')
    code = replace(code, "        _exit(2);", "        flow::stop(1, __LINE__);")
    require("fork(" not in code and "dup2(" not in code and "execl(" not in code, "Unexpected process launcher")
    (work / "launcher.inc").write_text(code)


def display(code):
    # A sampled texture is not necessarily a framebuffer. Read it through a
    # separate render target, then hand the original (or an explicit copy) to Java.
    code = replace(code, "(w == 3408 && h == 2272)", "(w == 3408 && h == 2272) || (w == 2272 && h == 3408)")
    code = replace(
        code,
        "    std::vector<uint32_t> read(",
        """
    std::vector<uint32_t> read(AHardwareBuffer *buffer) {
        return flow::probe(buffer);
    }
""",
        "    bool matches(",
    )
    code = replace(
        code,
        "        if (previous.buffer) {",
        "        flow::post(step, frame.buffer);\n        if (previous.buffer) {",
    )
    code = replace(
        code,
        '    const char *mode = getenv("LAB_NATIVE");',
        '    const char *mode = flow::direct ? "ahb" : "reader";',
    )
    code = replace(code, "_exit(4);", "flow::stop(4, __LINE__);")
    return (
        """#define FLOW_UNIT 4
#include "flow.hpp"
#include <vector>
namespace flow { std::vector<uint32_t> probe(AHardwareBuffer *); }
"""
        + code
    )


def link(work, ndk):
    gp = work / "gsi/gsi/gpud"
    require(file_sha(gp / "gpud.cpp") == GPUD, "Unexpected HXNU greeting source")
    require(file_sha(work / reims.LIB) == reims.LIB_DIGEST, "Unexpected Reims library")
    client(work)
    (work / "service.cpp").write_text(server((work / "adapter.cpp").read_text(), (gp / "gpud.cpp").read_text()))
    (work / "display.cpp").write_text(display((reims.HERE / "display.cpp").read_text()))
    return library(work, ndk, HERE / "flow.cpp", HERE / "retire.cpp")


def library(work, ndk, flow, retire):
    gp = work / "gsi/gsi/gpud"
    headers = work / "headers"
    includes = (
        work,
        HERE,
        reims.HERE,
        work / "delivery",
        gp,
        work / "gsi/gsi/kernel",
        work / "gsi/userland/arcturus",
        headers / "crates/reims-vgpu-c/include",
        headers / "crates/reims-vgpu-graphics/include",
        headers / "guest/kext/src",
    )
    out = work / "libflow.so"
    compiler = ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin/clang++"
    subprocess.run(
        [
            compiler,
            "--target=aarch64-linux-android35",
            "-std=c++17",
            "-fPIC",
            "-O2",
            "-DDARWIN_GPUD_REIMS=1",
            "-DRGFX_GUEST_ARM64=1",
            "-static-libstdc++",
            "-shared",
            "-Wl,--no-undefined",
            "-Wl,-soname,libflow.so",
            "-fvisibility=hidden",
            *(f"-I{d}" for d in includes),
            flow,
            HERE / "transfer.cpp",
            retire,
            "service.cpp",
            "display.cpp",
            work / reims.LIB,
            "-landroid",
            "-lnativewindow",
            "-lmediandk",
            "-lsync",
            "-llog",
            "-lm",
            "-ldl",
            "-lEGL",
            "-lGLESv3",
            "-o",
            out,
        ],
        check=True,
        cwd=work,
        env={"PATH": os.environ["PATH"], "TMPDIR": str(work), "LC_ALL": "C"},
        timeout=180,
    )
    return out


def compile_suite(source, headers, apk, ndk, work):
    errors = reims.build(source, headers, apk, ndk, work, composition=True)
    require(errors == 7, "The HXNU baseline changed")
    return link(work, ndk)
