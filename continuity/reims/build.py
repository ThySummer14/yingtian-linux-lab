"""Compile one incompatible source pair and a narrow adapter, entirely offline."""

import hashlib
import io
import os
import subprocess
import zipfile
from pathlib import Path

from continuity.graphics.build import GSI, NDK_REV, ROOT, stage
from deploy.assets import CATALOG, checked_data
from deploy.common import read_json, regular, require

from .adapter import adapt, display_adapter
from .inputs import prepare

HERE = Path(__file__).resolve().parent
PIN = {
    **GSI,
    "files": {**GSI["files"], "gsi/gpud/reims.cpp": "55e2acd9f909d40a43bdb66fed45f20e0f23d3e6"},
}
LIB = "libreims_vgpu.so"
APK = CATALOG["idroid"]
LIB_DIGEST = read_json(ROOT / "deploy/evidence/idroid-release.json")["libraries"][LIB]["sha256"]
INCOMPATIBLE = (
    "rgfxBlockNextRelease",
    "RgfxIdGrant",
    "rgfxIdChunkGrant",
    "kRgfxAccelMethodCpuPats",
    "RGFX_FEATURE_MANAGED_AT_OFFSET",
    "RVG_GUEST_ARCH_ARM64_IOS",
)


def library(apk, work):
    require(APK["tag"] == "v0.15.2" and regular(apk), "expected the pinned v0.15.2 APK")
    with apk.open("rb") as src:
        payload = checked_data(src, APK)
    with zipfile.ZipFile(io.BytesIO(payload)) as bundle:
        data = bundle.read("lib/arm64-v8a/" + LIB)
    require(hashlib.sha256(data).hexdigest() == LIB_DIGEST, "unexpected ARM64 Reims library")
    with (work / LIB).open("xb") as f:
        f.write(data)


def build(source, headers, apk, ndk, work, *, composition=False):
    ndk = ndk.resolve()
    require(
        "Pkg.Revision = " + NDK_REV in (ndk / "source.properties").read_text().splitlines(),
        "expected Android NDK r30",
    )
    library(apk, work)
    gsi, rr = work / "gsi", work / "headers"
    stage(source / "gsi.tgz", PIN, gsi)
    prepare(headers, rr)
    gp = gsi / "gsi/gpud"
    engine = gsi / "userland/arcturus"
    env = {"PATH": os.environ["PATH"], "TMPDIR": str(work), "LC_ALL": "C"}
    flags = [
        ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin/clang++",
        "--target=aarch64-linux-android30",
        "-std=c++17",
        "-O2",
        "-Wall",
        "-Wextra",
        "-DDARWIN_GPUD_REIMS=1",
        "-DRGFX_GUEST_ARM64=1",
    ]
    for include in (
        gp,
        gsi / "gsi/kernel",
        engine,
        rr / "crates/reims-vgpu-c/include",
        rr / "crates/reims-vgpu-graphics/include",
        rr / "guest/kext/src",
    ):
        flags.extend(("-I", include))

    def compile_files(*args, negative=False):
        return subprocess.run(
            [*flags, *args],
            cwd=work,
            env=env,
            check=not negative,
            timeout=180,
            capture_output=negative,
            text=True,
        )

    original = gp / "reims.cpp"
    result = compile_files("-fsyntax-only", original, negative=True)
    errors = [line for line in result.stderr.splitlines() if ": error: " in line]
    require(
        result.returncode == 1
        and len(errors) == 7
        and all(any("'" + name + "'" in msg for msg in errors) for name in INCOMPATIBLE)
        and any("duplicate case value 'kRgfxAccelMethodSubmit'" in msg for msg in errors),
        "the unmodified HXNU/Reims mismatch changed, recheck the pinned inputs",
    )
    lab = work / "adapter.cpp"
    code = adapt(original.read_text())
    extra = []
    if composition:
        from continuity.present.build import build as build_present

        build_present(headers, ndk, work / "delivery")
        code = display_adapter(code)
        extra = [
            "-I",
            HERE,
            "-I",
            work / "delivery",
            "-Wno-missing-field-initializers",
            HERE / "display.cpp",
            "-lmediandk",
        ]
        for command in (
            ["metal", "-c", HERE / "layers.metal", "-o", work / "layers.air"],
            ["metallib", work / "layers.air", "-o", work / "layers.metallib"],
        ):
            subprocess.run(["xcrun", "--sdk", "macosx", *command], check=True, cwd=work, timeout=90)
    lab.write_text(code)
    compile_files(
        "-static-libstdc++",
        *extra,
        "-o",
        work / "gpud-test",
        lab,
        *(gp / (name + ".cpp") for name in ("gpud", "kgsl", "kbase", "gles", "vulkan")),
        *sorted((engine / "vulkan/driver").glob("*.cpp")),
        work / LIB,
        "-lm",
        "-ldl",
        "-llog",
        "-landroid",
        "-lEGL",
        "-lGLESv3",
        "-lnativewindow",
        "-Wl,--gc-sections",
    )
    compile_files("-static-libstdc++", HERE / "handshake.cpp", "-o", work / "check", "-landroid")
    return len(errors)
