"""Build the upstream --try executable and two lab probes without running vendor scripts."""

import os
import subprocess
import tarfile
from pathlib import Path, PurePosixPath

from deploy.common import read_json, regular, require
from idroid.experiments.sources import blob_id

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GSI = read_json(HERE / "inputs.json")
METAL = read_json(HERE / "metal.json")
NDK_REV = "30.0.16248370"


def stage(archive, pin, dest):
    """Copy just the reviewed source and headers into a clean build directory."""
    require(regular(archive) and archive.stat().st_size <= 16 << 20, "需要本地的上游源码归档。")
    names = dict(pin["files"])
    prefix = pin["repository"].split("/")[1] + "-" + pin["commit"] + "/"
    dest.mkdir()
    with tarfile.open(archive, "r:gz") as tar:
        for entry in tar:
            name = entry.name.removeprefix(prefix)
            if not entry.name.startswith(prefix) or name not in pin["files"]:
                continue
            parts = PurePosixPath(name)
            require(
                entry.isfile()
                and name in names
                and not parts.is_absolute()
                and ".." not in parts.parts
                and 0 < entry.size <= 512 * 1024,
                "上游源码的类型、大小或名称不符。",
            )
            raw = tar.extractfile(entry).read()
            require(blob_id(raw) == names.pop(name), f"上游文件内容改变 {name}")
            output = dest / parts
            output.parent.mkdir(exist_ok=True, parents=True)
            with output.open("xb") as f:
                f.write(raw)
    require(not names, "源码归档缺少指定版本的文件。")


def build(source, ndk, work):
    ndk = ndk.resolve()
    require(
        "Pkg.Revision = " + NDK_REV in (ndk / "source.properties").read_text().splitlines(),
        "此实验固定 Android NDK r30。",
    )
    gsi, metal = work / "gsi", work / "metal"
    stage(source / "gsi.tgz", GSI, gsi)
    stage(source / "metal.tgz", METAL, metal)
    engine = gsi / "userland/arcturus"
    gpud = gsi / "gsi/gpud"
    clang = ndk / "toolchains/llvm/prebuilt/darwin-x86_64/bin/clang++"
    glslc = ndk / "shader-tools/darwin-x86_64/glslc"
    env = {"PATH": os.environ["PATH"], "TMPDIR": str(work), "LC_ALL": "C"}

    def run(*args):
        subprocess.run(args, cwd=work, check=True, env=env, timeout=180)

    def objects(src):
        return sorted((src / "vulkan/driver").glob("*.cpp"))

    def link(name, root, *extra):
        run(
            clang,
            "--target=aarch64-linux-android30",
            "-std=c++17",
            "-O2",
            "-Wall",
            "-Wextra",
            "-static-libstdc++",
            "-I",
            root,
            "-o",
            work / name,
            *objects(root),
            *extra,
            "-lm",
            "-ldl",
            "-llog",
            "-landroid",
            "-lnativewindow",
            "-Wl,--gc-sections",
        )

    for file in ("probe.comp", "panel.vert", "panel.frag", "card.frag"):
        run(glslc, "--target-env=vulkan1.1", "-O", HERE / file, "-o", work / (file + ".spv"))

    # Same units and target as gsi/gpud/build.sh with REIMS unset.
    link(
        "stock", engine, "-I", gpud, "-I", gsi / "gsi/kernel", *sorted(gpud.glob("*.cpp")), "-lEGL", "-lGLESv3"
    )
    link("arcturus", engine, HERE / "probe.cpp")
    link("common", metal, "-DHXNU_COMMON_ENGINE", HERE / "probe.cpp")
