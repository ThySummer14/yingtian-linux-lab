"""Build release sources without installing an APK, creating keys, or running device software."""

import argparse
import json
import os
import re
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import native_match
from study import CACHE, PIN, WORK, release_file

BRIDGES = (
    "audio/o3_aaudio_sink",
    "audio/o3_aidl_audio_sink",
    "audio/o3_aidl_audio_source",
    "bluetooth/o3_aidl_bt_bridge",
    "sensors/o3_sensor_bridge",
    "camera/o3_cam_bridge",
    "fingerprint/o3_aidl_fp_bridge",
    "npu/o3_npu_sidecar",
)
JAVA = "android_switcher/src/"
UI = ("AndroidManifest.xml", "res/drawable/ic_omarchy.xml", "java/com/o3lab/switcher/MainActivity.java")


def call(*args, **kwargs):
    proc = subprocess.run(args, capture_output=True, check=False, text=True, timeout=90, **kwargs)
    if proc.returncode:
        raise RuntimeError(f"{Path(args[0]).name}: {proc.stderr[-800:]}")
    return proc


def switcher(out, official, sdk, platform, version, dex, legacy=False):
    jdk = Path(os.environ["JAVA_HOME"]).resolve() / "bin"
    javac = Path(os.environ["JAVA8_HOME"]).resolve() / "bin/javac" if legacy else jdk / "javac"
    jar = sdk / "platforms" / ("android-" + platform) / "android.jar"
    tools = sdk / "build-tools" / version
    compiler = sdk / "build-tools" / dex / "lib/d8.jar"
    aapt = tools / "aapt2"
    for name in ("gen", "classes", "dex"):
        (out / name).mkdir()
    call(aapt, "compile", "--dir", "res", "-o", "res.zip", cwd=out)
    call(
        aapt,
        "link",
        "-I",
        jar,
        "--manifest",
        "AndroidManifest.xml",
        "--java",
        "gen",
        "--min-sdk-version",
        "31",
        "--target-sdk-version",
        "34",
        "--auto-add-overlay",
        "-o",
        "unsigned.apk",
        "res.zip",
        cwd=out,
    )
    call(
        javac,
        "-proc:none",
        "-encoding",
        "UTF-8",
        "-source",
        "8",
        "-target",
        "8",
        "-classpath",
        jar,
        "-d",
        "classes",
        "gen/com/o3lab/switcher/R.java",
        UI[-1],
        cwd=out,
    )
    classes = sorted((out / "classes").rglob("*.class"))
    call(
        jdk / "java",
        "-cp",
        compiler,
        "com.android.tools.r8.D8",
        "--release",
        "--min-api",
        "31",
        "--lib",
        jar,
        "--output",
        "dex",
        *classes,
        cwd=out,
    )
    with ZipFile(out / "unsigned.apk", "a") as apk:
        apk.write(out / "dex/classes.dex", "classes.dex")
    aapt_version = call(aapt, "version")
    java_version = call(javac, "-version")
    report = {
        "aapt": (aapt_version.stdout or aapt_version.stderr).strip(),
        "platform": platform,
        "build_tools": version,
        "d8": dex,
        "javac": (java_version.stdout or java_version.stderr).strip(),
        "class_count": len(classes),
        "signed_by_lab": False,
        "installed": False,
        "entries": {},
    }
    with ZipFile(out / "unsigned.apk") as built, ZipFile(official) as original:
        for name in sorted(built.namelist()):
            if name.endswith("/"):
                continue
            item = built.read(name)
            report["entries"][name] = {
                "local_sha256": sha256(item).hexdigest(),
                "identical": name in original.namelist() and item == original.read(name),
            }
        signature = {"META-INF/MANIFEST.MF", "META-INF/OMARCHY.SF", "META-INF/OMARCHY.RSA"}
        if len(set(original.namelist())) != len(original.namelist()):
            raise ValueError("Duplicate APK member")
        report["release_other_files"] = sorted(set(original.namelist()) - set(built.namelist()) - signature)
    return report


def native(out, sources):
    ndk = Path(os.environ["ANDROID_NDK_HOME"]).resolve()
    (tools,) = (ndk / "toolchains/llvm/prebuilt").glob("*/bin")
    readelf = tools / "llvm-readelf"
    compiler = tools / "clang"
    data = {"ndk": (ndk / "source.properties").read_text().split("Pkg.Revision = ")[1].splitlines()[0], "apis": {}}
    for api in (29, 37):
        rows = {}
        for name, src in sources.items():
            binary = out / (name + "-" + str(api))
            build = call(
                compiler,
                "--target=aarch64-linux-android" + str(api),
                "-O2",
                src.name,
                "-ldl",
                "-lm",
                "-o",
                binary.name,
                cwd=out,
            )
            info = call(readelf, "-h", "-l", "-d", binary).stdout
            if "AArch64" not in info or "ELF64" not in info or "/system/bin/linker64" not in info:
                raise ValueError("Unexpected target: " + name)
            original = out / (name + ".distributed")
            rows[name] = {
                "target": "AArch64 Bionic",
                "warnings": build.stderr.count("warning:"),
                "libraries": sorted(re.findall(r"Shared library: \[(.*?)\]", info)),
                "identical": binary.read_bytes() == original.read_bytes() if original.exists() else None,
            }
        data["apis"][str(api)] = rows
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--matrix", action="store_true", help="also compare platform 34, D8 30.0.3 / 34.0.0")
    p.add_argument("--matched", action="store_true", help="rebuild the seven prebuilt ELFs with NDK r27c / r29")
    p.add_argument("--javac8", action="store_true", help="also compare JDK 8 with platform 34 and D8 30.0.3")
    args = p.parse_args()
    for name, spec in (("release.zip", PIN["archives"]["release.zip"]), ("OmarchySwitch.apk", PIN["apk"])):
        release_file(name, spec, args.fetch)
    root = WORK / "results"
    root.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix="boom-build-", dir=root))
    prefix = PIN["repository"].split("/")[1] + "-" + PIN["tag"] + "/"
    sources = {}
    with ZipFile(CACHE / "release.zip") as package:
        for path in BRIDGES:
            name = Path(path).name
            src = "npu_engine/" + name if path.startswith("npu/") else "bridges/" + path
            sources[name] = folder / (name + ".c")
            sources[name].write_bytes(package.read(prefix + src + ".c"))
            original = prefix + "prebuilt/host/" + path
            if original in package.namelist():
                (folder / (name + ".distributed")).write_bytes(package.read(original))
        shipped = [
            name
            for name in package.namelist()
            if name.startswith(prefix + "prebuilt/host/") and not name.endswith("/")
        ]
        if len(shipped) != len(list(folder.glob("*.distributed"))):
            raise ValueError("Incomplete host bridge inventory")
        for path in UI:
            target = folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(package.read(prefix + JAVA + path))
    sdk = Path(os.environ["ANDROID_HOME"]).resolve()
    result = {"commit": PIN["commit"], "native": native(folder, sources), "switcher": {}}
    if args.matched:
        result["matched"] = native_match.compare(folder, folder)
    java = Path(os.environ["JAVA_HOME"]).resolve() / "bin/java"
    signer = sdk / "build-tools/37.0.0/lib/apksigner.jar"
    status = call(java, "-jar", signer, "verify", "--verbose", CACHE / "OmarchySwitch.apk")
    result["release"] = {
        "sha256": PIN["apk"]["sha256"],
        "v3_verified": "Verified using v3 scheme (APK Signature Scheme v3): true" in status.stdout,
    }
    variants = [("37.0", "37.0.0", "37.0.0", False)]
    if args.matrix:
        variants += [("34", "34.0.0", "34.0.0", False), ("34", "34.0.0", "30.0.3", False)]
    if args.javac8:
        variants.append(("34", "34.0.0", "30.0.3", True))
    for platform, version, dex, legacy in variants:
        label = f"android-{platform}-d8-{dex}" + ("-javac8" if legacy else "")
        out = folder / label
        for path in UI:
            (out / path).parent.mkdir(parents=True, exist_ok=True)
            (out / path).write_bytes((folder / path).read_bytes())
        result["switcher"][label] = switcher(out, CACHE / "OmarchySwitch.apk", sdk, platform, version, dex, legacy)
    path = folder / "build.json"
    path.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    print("Recorded", path)


if __name__ == "__main__":
    main()
