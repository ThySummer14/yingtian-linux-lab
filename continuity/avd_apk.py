"""Build the lab's no-permission instrumentation apps only in temporary directories."""

import os
import secrets
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from deploy.common import file_sha, regular, require

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "idroid/.work/phase2/tools"
LIBS = {
    "lab.yingtian.panel": {"libcard.so"},
    "lab.yingtian.window": {"libflow.so", "libreims_vgpu.so"},
    "lab.yingtian.ipc": {"libflow.so", "libreims_vgpu.so"},
}
PINS = {
    "android/platforms/android-37.2/android.jar": "2507cf762abe2171a8cb3c289837fc71f2e66e598f396f1cc10bb7dc10020329",
    "android/build-tools/37.0.0/lib/apksigner.jar": "2defad215d7ff52968a409cde528cdaef7918b115e276b8e3378ca7a178e4180",
    "android/build-tools/37.0.0/lib/d8.jar": "a26ee56252adcff6752c379ae255a0ad538ebec60189e078ec6855487107637d",
}


def check_manifest(raw, package):
    manifest = ET.fromstring(raw)
    name = "{http://schemas.android.com/apk/res/android}"
    split = package == "lab.yingtian.ipc"
    if split:
        service = manifest.find("application/service")
        require(
            service is not None
            and len(service) == 0
            and service.attrib
            == {name + "name": ".Producer", name + "exported": "false", name + "process": ":renderer"},
            "Expected the app-private renderer service",
        )
    require(
        package in LIBS
        and manifest.get("package") == package
        and [el.tag for el in manifest] == ["uses-sdk", "application", "instrumentation"]
        and [el.tag for el in manifest.find("application")]
        == (["activity", "service"] if split else ["activity"])
        and manifest.find("application/activity").get(name + "exported") == "false"
        and manifest.find("instrumentation").get(name + "targetPackage") == package
        and manifest.find("instrumentation").get(name + "name") == ".Check"
        and manifest.find("application/activity").get(name + "name") == ".Panel",
        "Unexpected lab app or permission",
    )


def assemble(work, source, app_pins, native):
    package = "lab.yingtian." + source.name
    require(package in LIBS, "Unexpected test package")
    work = work.resolve()
    work.mkdir(exist_ok=True)
    require(
        not any(
            os.path.lexists(work / x)
            for x in ("classes", "base.apk", "aligned.apk", "classes.dex", source.name + ".apk")
        ),
        "Expected a fresh test directory",
    )
    android = TOOLS / "android"
    bt = android / "build-tools/37.0.0"
    sdk = android / "platforms/android-37.2/android.jar"
    jdk = TOOLS / "jdk21/bin"
    ndk = TOOLS / "android-ndk-r30"
    require(all(file_sha(source / name) == sha for name, sha in app_pins.items()), "Lab application changed")
    require(all(file_sha(TOOLS / name) == sha for name, sha in PINS.items()), "Unexpected Android SDK")
    require("Pkg.Revision = 30.0.16248370" in (ndk / "source.properties").read_text(), "Expected NDK r30")
    manifest = source / "AndroidManifest.xml"
    check_manifest(manifest.read_bytes(), package)
    env = {"PATH": os.defpath, "HOME": str(work), "TMPDIR": str(work), "LC_ALL": "C"}
    settings = ["-Duser.home=" + str(work), "-Djava.io.tmpdir=" + str(work), "-XX:-UsePerfData"]
    private = ["-J" + arg for arg in settings]

    def run(*args, payload=None):
        result = subprocess.run(
            args, input=payload or b"", env=env, cwd=work, capture_output=True, timeout=60, check=False
        )
        require(result.returncode == 0, "Lab build step failed: " + Path(args[0]).name)
        return result.stdout.decode("utf-8", errors="replace")

    libraries = native(work, ndk, run)
    require(
        {lib.name for lib in libraries} == LIBS[package] and len(libraries) == len(LIBS[package]),
        "Unexpected native libraries",
    )
    for lib in libraries:
        require(regular(lib) and 0 < lib.stat().st_size <= 128 * 1024**2, "Expected a native library")
        with lib.open("rb") as handle:
            head = handle.read(20)
        require(
            head[:7] == b"\x7fELF\x02\x01\x01" and head[16:20] == b"\x03\0\xb7\0",
            "Expected a little-endian ARM64 shared library",
        )
    classes = work / "classes"
    classes.mkdir()
    run(
        jdk / "javac",
        *private,
        "-proc:none",
        "--release",
        "11",
        "-encoding",
        "UTF-8",
        "-Werror",
        "-Xlint:all,-options",
        "-classpath",
        sdk,
        "-d",
        classes,
        source / "Panel.java",
        source / "Check.java",
        *([source / "Producer.java"] if package == "lab.yingtian.ipc" else []),
    )
    java = [jdk / "java", *settings]
    run(
        *java,
        "-cp",
        bt / "lib/d8.jar",
        "com.android.tools.r8.D8",
        "--lib",
        sdk,
        "--min-api",
        "35",
        "--output",
        work,
        *sorted(classes.rglob("*.class")),
    )
    apk = work / "base.apk"
    run(bt / "aapt2", "link", "-I", sdk, "--manifest", manifest, "-o", apk)
    with zipfile.ZipFile(apk, "a", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(work / "classes.dex", "classes.dex")
        for lib in libraries:
            bundle.write(lib, "lib/arm64-v8a/" + lib.name)
    aligned = work / "aligned.apk"
    run(bt / "zipalign", "-P", "16", "4", apk, aligned)
    signed = work / (source.name + ".apk")
    # New random material for this disposable directory only. No existing key, account or signing config.
    line = secrets.token_hex(24).encode("ascii") + b"\n"
    signer = [*java, "-jar", bt / "lib/apksigner.jar"]
    with tempfile.TemporaryDirectory(dir=work) as signing:
        temporary = Path(signing) / "one-use.p12"
        run(
            jdk / "keytool",
            *private,
            "-genkeypair",
            "-keystore",
            temporary,
            "-storetype",
            "PKCS12",
            "-alias",
            "panel",
            "-keyalg",
            "EC",
            "-groupname",
            "secp256r1",
            "-validity",
            "1",
            "-dname",
            "CN=Ephemeral Panel",
            payload=line * 2,
        )
        run(
            *signer,
            "sign",
            "--ks",
            temporary,
            "--ks-pass",
            "stdin",
            "--v4-signing-enabled",
            "false",
            "--out",
            signed,
            aligned,
            payload=line,
        )
    run(*signer, "verify", signed)
    check = run(bt / "aapt2", "dump", "badging", signed)
    require("package: name='" + package + "'" in check and "uses-permission" not in check, "Unexpected APK")
    return signed
