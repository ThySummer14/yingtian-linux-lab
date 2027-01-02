"""Offline build of the independent GLES card experiment."""

from pathlib import Path

from continuity import avd_apk

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOLS = avd_apk.TOOLS
PINS = avd_apk.PINS
PATTERN = HERE.parent / "reims/pattern.hpp"
PACKAGE = "lab.yingtian.panel"
APP = {
    "AndroidManifest.xml": "67ebf86b6d0b394d95c562fa947faf81dc3bc42f519ff325124ae51511b454b0",
    "Panel.java": "29ab4078e265f3321d40121559708791a448779122fbf6e7b357d2ad57e28f08",
    "Check.java": "ed6f0604532205a21be06ae3aee985f1c380d7d0d2ec545cde85cc9f75abcd54",
    "card.cpp": "f9956686fd035d139048acbe60dd364dfd0e2165681964c6789dbdc08222743b",
}


def check_manifest(raw):
    avd_apk.check_manifest(raw, PACKAGE)


def native(work, ndk, run):
    lib = work / "libcard.so"
    run(
        ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin/clang++",
        "--target=aarch64-linux-android35",
        "-std=c++17",
        "-static-libstdc++",
        "-O2",
        "-shared",
        "-fPIC",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wl,--no-undefined",
        HERE / "card.cpp",
        "-landroid",
        "-lEGL",
        "-lGLESv3",
        "-o",
        lib,
    )
    return [lib]


def build(work):
    return avd_apk.assemble(work, HERE, APP, native)
