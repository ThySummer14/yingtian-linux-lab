# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the checked Reims producer and frame parser in two private Android processes."""

from pathlib import Path

from continuity import avd_apk
from continuity.reims import build as reims
from continuity.reims.inputs import _read
from continuity.window import apk, build as window
from continuity.window.build import replace
from deploy.common import file_sha, require

HERE = Path(__file__).resolve().parent
PACKAGE = "lab.yingtian.ipc"
APP = {
    "AndroidManifest.xml": "22a653601ed89ac95c4ca8f0cb9c0126e39acddc348ebd7b09a996b04c4fa9cd",
    "Producer.java": "c8d62602977ee562de2702bcb540b933027746d15504286be88d930d93ebc54a",
}


def extract(source, start, end):
    require(source.count(start) == 1, "Unexpected source anchor")
    i = source.index(start)
    require(source.count(end, i) == 1, "Unexpected end of source slice")
    return source[i : source.index(end, i)]


def instrumentation():
    # Keep the same app window, NDK callback, pixel formula and sampling loop.
    code = (window.HERE / "Check.java").read_text().replace(apk.PACKAGE, PACKAGE)
    code = replace(
        code, "    private static native boolean begin(", "", "    private static native HardwareBuffer take("
    )
    code = replace(
        code,
        "    private static native int bridge();",
        """
    private static native boolean visibility(boolean showing);
    private static native String measurements();""",
    )
    return replace(
        code,
        '            control = "control".equals(route);',
        """
            require("reader".equals(route) || "ahb".equals(route));
            require("ndk".equals(api));
            ndk = true;
            boolean turn = "turn".equals(mode);
            require("original".equals(mode) || (turn && ("small".equals(size) || "wide".equals(size))));
            useSize(size);
            System.loadLibrary("flow");
            prepare();
            check();
            reason = 3;
            try (Producer.Connection session =
                     Producer.connect(getTargetContext(), "ahb".equals(route), W, H)) {
                for (step = 1; step <= 4; ++step) {
                    require(send() == null);
                    if (step > 1) retire(step - 1);
                    check();
                    if (step == 2 && turn) {
                        require(visibility(false));
                        rotateWithFrame();
                        require(visibility(true));
                    }
                }
                finishFrames();
                reason = 16;
                require(released == 4 && validFences == 4 && session.finish() && done());
                require(!duplicate.get());
                result.putString("window", "ok;" + size + ";ndk;" + route + ";" + mode + ";0" +
                        report + ";wire=" + measurements());
            }
""",
        "            ok = true;",
    )


def assemble(work, library):
    src = work / "ipc"
    src.mkdir()
    for folder, pins in [(apk.HERE, apk.APP), (HERE, APP)]:
        require(
            all(file_sha(folder / path) == digest for path, digest in pins.items()), "Unexpected Java input"
        )
    for name in APP:
        (src / name).write_bytes((HERE / name).read_bytes())
    (src / "Panel.java").write_text((apk.HERE / "Panel.java").read_text().replace(apk.PACKAGE, PACKAGE))
    (src / "Check.java").write_text(instrumentation())
    pins = {**APP, **{name: file_sha(src / name) for name in ("Panel.java", "Check.java")}}
    return avd_apk.assemble(work / "test", src, pins, lambda *_: (library, work / reims.LIB))


def delivery(work, headers):
    # Preserve the id and negotiation flags already present in each frame.
    # The base adapter selects only a subset of the same fields.
    folder = work / "delivery"
    receiver = folder / "receiver.inc"
    code = replace(receiver.read_text(), "b->height, p.c, fence};", "b->height, p.c, fence, p.d, id};")
    name = "app/jni/display.c"
    original = _read(headers / "idroid.tar.gz", name.__eq__)[name].decode()
    function = extract(original, "static int send_released(", "typedef void (*SetBufferWithRelease)")
    # C++ needs an explicitly unsigned value in the aggregate initializer.
    function = replace(
        function, "fence >= 0 ? kDisplayReleaseFence : 0", "fence >= 0 ? unsigned(kDisplayReleaseFence) : 0u"
    )
    receiver.write_text(code + "\n" + function)

    header = folder / "display_out.hpp"
    code = header.read_text()
    control = extract(code, "void one_control(int socket_fd)", "} while (false); }")
    counted = replace(
        control,
        "        HeldAhb released_ahb",
        """        lab_last = p;
        if (with_fence) ++lab_fences;
        HeldAhb released_ahb""",
    )
    header.write_text(replace(code, control, "unsigned lab_fences = 0;\nDisplayPacket lab_last{};\n" + counted))


def display():
    # Replace only the same-process connection, receive and acknowledgement.
    # Reuse both the Reims source readback and the independent GLES comparison.
    code = window.display((reims.HERE / "display.cpp").read_text())
    code = replace(code, '#include "flow.hpp"', '#include "wire.hpp"')
    code = replace(code, "    int fence;", "    int fence;\n    uint32_t flags;\n    uint64_t id;")
    code = replace(code, "    int socket[2]{};\n", "")
    code = replace(code, "    void control(", "", "    unsigned w =")
    code = replace(code, "    Frame previous{};\n", "")
    code = replace(code, "        CHECK(socketpair(", "", "        host.width_ =")
    code = replace(code, "host.link_ = socket[0];", "host.link_ = split::wire;")
    code = replace(
        code,
        "        control({kDisplayShowing",
        """        receive_control();
        CHECK(host.get_id_ && host.release_fences_);
        expect_request(1);
""",
        "        CHECK(host.showing());",
    )
    match = extract(code, "    bool matches(", "    void ack(")
    match = replace(match, "bool rgba) const", "bool rgba, unsigned w, unsigned h)")
    code = replace(code, "struct Lab {", "static " + match.strip() + "\nstruct Lab {")
    code = replace(
        code,
        "    std::vector<uint32_t> read(",
        """    bool matches(const void *data, unsigned step, bool rgba) const {
        return ::matches(data, step, rgba, w, h);
    }
#include "host.inc"
""",
        "        uint32_t width = 0, height = 0;",
    )
    code = replace(
        code,
        "        previousStep = step;",
        "        previousStep = step;\n        if (step < 4) expect_request(step + 1);",
    )
    code = replace(
        code,
        """        ack(previous);
        rvg_display_frame_release(saved);""",
        """        acknowledge_previous();
        CHECK(fenced == 4);
        rvg_display_frame_release(saved);""",
    )
    code = replace(
        code,
        "        CHECK(!previous.buffer",
        """        CHECK(!saved && previousStep == 4);
        {
            std::lock_guard<std::mutex> hold(host.lock_);
            CHECK(host.held_.empty() && host.held_ahb_.empty());
        }
""",
        "        AImageReader_delete(",
    )
    code = replace(code, "        for (int fd : socket)", "", "        fprintf(stderr,")
    return code + '\n#include "viewer.inc"\n'


def link(work, ndk, headers):
    gp = work / "gsi/gsi/gpud/gpud.cpp"
    require(file_sha(gp) == window.GPUD and file_sha(work / reims.LIB) == reims.LIB_DIGEST, "Wrong libraries")
    window.client(work)
    (work / "service.cpp").write_text(window.server((work / "adapter.cpp").read_text(), gp.read_text()))
    for path in ("wire.hpp", "viewer.inc", "host.inc"):
        (work / path).write_bytes((HERE / path).read_bytes())
    engine = extract(
        (window.HERE / "flow.cpp").read_text(),
        "static void run() {",
        "    std::lock_guard<std::mutex> hold(link.mutex);",
    )
    (work / "worker.inc").write_text(engine + "}\n")
    delivery(work, headers)
    (work / "display.cpp").write_text(display())
    retired = replace(
        (window.HERE / "retire.cpp").read_text(), "Java_lab_yingtian_window_", "Java_lab_yingtian_ipc_"
    )
    retired = replace(retired, '#include "flow.hpp"', '#include "wire.hpp"')
    retired = replace(
        retired, "    pollfd fence{fd,", "    split::forward_fence(step, fd);\n    pollfd fence{fd,"
    )
    (work / "retire.cpp").write_text(retired)
    return window.library(work, ndk, HERE / "render.cpp", work / "retire.cpp")


def build(source, headers, apk_path, ndk, work):
    require(reims.build(source, headers, apk_path, ndk, work, composition=True) == 7, "HXNU baseline changed")
    return assemble(work, link(work, ndk, headers))
