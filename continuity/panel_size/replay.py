"""Compile only reviewed Java inputs from two local, immutable iDroid archives."""

import subprocess
import tarfile
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from deploy.common import digest, regular, require

HERE = Path(__file__).resolve().parent
PROBE = HERE / "PanelProbe.java"
ARCHIVES = {
    "v0.15.2": (
        "416b5ad430f1c04372f9f898c2e93a744d14bb53",
        "a217e8f073f54ac78830506f913cfe46e2727d4dee701953f36029bc14e762be",
    ),
    "merged": (
        "88c51a0dbc2a5cef32290933f65245e374158ada",
        "4a5cf64c45f249b21341a3158197237a6667600eee389e5e3f60fa3777e73799",
    ),
}
CLASSES = ("BootStats", "DesktopShape", "MacDesktop")
ACTIVITIES = ("MainActivity", "SettingsActivity", "SetupActivity")


def sources(archive, version):
    commit, sha = ARCHIVES[version]
    require(regular(archive), "请提供普通文件形式的 iDroid 归档。")
    paths = ["app/AndroidManifest.xml", "tools/fwprep/macos.go"]
    paths += [f"app/src/dev/idroid/panel/{n}.java" for n in (*CLASSES, "Gpu", "Kernel", "PanelView")]
    paths += [f"tests/android/{n}Test.java" for n in (*CLASSES, "GpuDriver")]
    with archive.open("rb") as stream:
        require(digest(stream) == sha, f"{version} 源码归档指纹不符。")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as tar:
            return {
                Path(name).name: tar.extractfile(f"iDroid-{commit}/{name}").read().decode("utf-8")
                for name in paths
            }


def fragment(source, start, end):
    require(source.count(start) == 1, "找不到唯一的上游代码片段。")
    pos = source.index(start) + len(start)
    return source[pos : source.index(end, pos)]


def method(source, signature):
    start = source.index(signature)
    return source[start : source.index("\n    }", start) + len("\n    }")]


def harness(files, merged):
    gpu = files["Gpu.java"]
    kernel = files["Kernel.java"]
    call = "camera, macPanelSpec, awaitPrep" if merged else "camera, awaitPrep"
    require(
        f"graphics = Gpu.start(c, home, display, lighter, autoQuality, {call});" in kernel
        and "macPanelSpec = effectiveMacPanelSpec(c, extra);" in kernel,
        "内核与图形服务传参路径不符。",
    )
    parts = {
        "RESOLVER": method(kernel, "private static String effectiveMacPanelSpec("),
        "HOST_ARGS": fragment(gpu, "if (device == Device.MAC) {", "} else if (drawn != null)"),
        "VIEW": fragment(
            files["PanelView.java"],
            "naturalScroll = MacDesktop.effectiveNaturalScroll(MacDesktopPrefs.load(context));",
            "} else {\n            defaultAspect = device.aspect;",
        ),
        "HOST_METHOD": "",
        "GPU_CHECKS": "",
    }
    if merged:
        parts["HOST_METHOD"] = method(gpu, "static String macHostMode(")
        parts["GPU_CHECKS"] = fragment(
            files["GpuDriverTest.java"],
            'throw new AssertionError("mac does not read identity panel");',
            "if (Gpu.RefreshMode.resolve(",
        )
    code = PROBE.read_text(encoding="utf-8")
    for key, body in parts.items():
        code = code.replace("// " + key, body)
    return code


def orientations(manifest):
    ns = "{http://schemas.android.com/apk/res/android}"
    nodes = ElementTree.fromstring(manifest).findall("./application/activity")
    names = {node.get(ns + "name"): node.get(ns + "screenOrientation") for node in nodes}
    return {name: names["." + name] for name in ACTIVITIES}


def run_version(archive, version, arguments):
    files = sources(archive, version)
    # Check the policy in the pinned firmware preparation source. No firmware is needed.
    require("if ppi < 190 {\n\t\tppmm *= 2" in files["macos.go"], "fwprep 密度分界变化。")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in CLASSES:
            for suffix in (".java", "Test.java"):
                path = root / (name + suffix)
                path.write_text(files[path.name], encoding="utf-8")
        (root / PROBE.name).write_text(harness(files, version == "merged"), encoding="utf-8")
        javac = ["javac", "-proc:none", "-encoding", "UTF-8", "-classpath", ".", "-d", "."]
        subprocess.run([*javac, *sorted(p.name for p in root.glob("*.java"))], cwd=root, check=True, timeout=60)

        def java(name, *args):
            cmd = ["java", "-ea", "-cp", ".", "dev.idroid.panel." + name, *args]
            return subprocess.check_output(cmd, cwd=root, text=True, timeout=30)

        for name in CLASSES:
            java(name + "Test")
        rows = []
        for line in java("PanelProbe", *arguments).splitlines():
            name, panel, mode, ratio = line.split()
            rows.append([name, panel, mode, int(ratio)])
    return {"orientation": orientations(files["AndroidManifest.xml"]), "rows": rows}
