"""Static APK inspection and unsigned rebuild. No network, adb, Gradle or upstream scripts."""

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from deploy.common import file_sha, regular, require

REVISION = "817ca748d4f0e8cfbce370f33eede49b8b4c4e31"
SIGNER = "cc930f487b189f7589adde7ac8b846eafc55dbc498d771bd78eb8d108d711f13"
DEX = "30b1ff7c5e41d47f8f65137fea4fe97b2e87c365d481b6043191f04bfbf914e7"
EXTRA = "assets/milin-release.json"
ARCHIVE = "relay-milinos.tgz"
CURRENT = "MilinConsole.apk"
PREVIOUS = "MilinConsole-1.0.apk"
PINS = {
    ARCHIVE: "27ea480515c63c34119901b5c1a70ce6a305f9e413fb880f673f6858045f887b",
    CURRENT: "e899dca0f36d395c12ea49ab0ec20d16377fd061216434d480f9ae79717face2",
    PREVIOUS: "30ec5c4b12be3d51ca72d6d0d6885ae09f46a427f4d806f2b30f2f6a9a5aadf5",
    "android-36.jar": "d9eb9da824d9e247a352f570f01e1169e725b2954bca9e283a71786c59b59f9a",
    "d8-35.jar": "305622ad00535684534eb8f742cbf5e628a9abc09d8ea4d39d1babb95bf0cee5",
}
JAVA = ("ConsoleLanguage", "EntryActivity", "InstallerActivity", "MainActivity", "RetryHttps", "RootParts")
SCRIPTS = ("assets/milinos-install.sh", "assets/session-update.sh")
INPUTS = {
    *(name + ".java" for name in JAVA),
    *SCRIPTS,
    "AndroidManifest.xml",
    "res/drawable/console_icon.xml",
    "res/xml/network_security_config.xml",
    *(f"res/drawable-nodpi/jahua_{name}.png" for name in ("bloom", "bud", "seed")),
}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def checked(path, name):
    require(regular(path) and path.stat().st_size <= 32 << 20, f"Missing or oversized file {name}")
    raw = path.read_bytes()
    require(digest(raw) == PINS[name], f"Unexpected file {name}")
    return raw


def stage(raw, work):
    prefix = f"MilinOS-{REVISION}/console-android/"
    seen = set()
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r|gz") as src:
        for f in src:
            name = f.name.removeprefix(prefix)
            if not f.name.startswith(prefix) or name not in INPUTS:
                continue
            require(f.isfile() and name not in seen and 0 < f.size <= 512 * 1024, "Unexpected console input")
            seen.add(name)
            target = work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(src.extractfile(f).read())
    require(seen == INPUTS, "Incomplete console sources")


def entries(apk):
    with zipfile.ZipFile(apk) as bundle:
        names = bundle.namelist()
        require(len(set(names)) == len(names) and len(names) <= 32, "Unexpected APK contents")
        return {name: bundle.read(name) for name in names}


def certificate(text):
    certs = re.findall(r"certificate SHA-256 digest: ([a-f0-9]{64})$", text, re.MULTILINE)
    require(
        certs == [SIGNER] and "Number of signers: 1" in text.splitlines(), "Unexpected signing certificate"
    )
    for version in ("v2", "v3"):
        require(
            re.search(rf"^Verified using {version} scheme .*: true$", text, re.MULTILINE),
            f"Missing signature {version}",
        )
    return {"certificate_sha256": certs[0], "v2": True, "v3": True}


def inspect_apk(run, bt, java, path, version, code):
    report = certificate(
        run(java, "-jar", bt / "lib/apksigner.jar", "verify", "--verbose", "--print-certs", path)
    )
    run(bt / "zipalign", "-c", "4", path)
    info = run(bt / "aapt2", "dump", "badging", path)
    require(
        f"package: name='org.milin.console' versionCode='{code}' versionName='{version}' " in info
        and "minSdkVersion:'26'" in info
        and "targetSdkVersion:'35'" in info
        and "compileSdkVersion='36'" in info
        and "application-debuggable" not in info,
        "Unexpected APK metadata",
    )
    permissions = sorted(re.findall(r"^uses-permission: name='([^']+)'", info, re.MULTILINE))
    require(
        permissions == ["android.permission.INTERNET", "android.permission.SYSTEM_ALERT_WINDOW"],
        "Permissions changed",
    )
    return dict(
        report,
        package="org.milin.console",
        version=version,
        code=code,
        permissions=permissions,
        min_api=26,
        target_api=35,
        compile_api=36,
        aligned=True,
    )


def compile_apk(run, root, tools, jdk, platform, d8, mode):
    out = root / mode
    classes, dex = out / "classes", out / "dex"
    classes.mkdir(parents=True)
    dex.mkdir()
    flags = ["-proc:none", "-Werror", "-encoding", "UTF-8", "--release", "8"]
    flags.append("-Xlint:all,-options" if mode == "sdk37" else "-Xlint:all")
    if mode == "match":
        flags.append("-XDdeduplicateLambdas=false")
    run(jdk / "bin/javac", *flags, "-classpath", platform, "-d", classes, *sorted(root.glob("*.java")))
    compiled = sorted(classes.rglob("*.class"))
    require(len(compiled) == 17, "Unexpected class file count")
    run(
        jdk / "bin/java",
        "-cp",
        d8,
        "com.android.tools.r8.D8",
        "--lib",
        platform,
        "--min-api",
        "26",
        "--output",
        dex,
        *compiled,
    )
    unsigned, aligned = out / "unsigned.apk", out / "aligned.apk"
    run(
        tools / "aapt",
        "package",
        "-M",
        root / "AndroidManifest.xml",
        "-S",
        root / "res",
        "-I",
        platform,
        "-A",
        root / "assets",
        "-F",
        unsigned,
    )
    run(tools / "aapt", "add", unsigned, "classes.dex", cwd=dex)
    run(tools / "zipalign", "4", unsigned, aligned)
    return aligned


def compare(built, official):
    require(set(official) - {EXTRA} == set(built), "Unexpected rebuilt files")
    dex = built["classes.dex"]
    require(dex.startswith(b"dex\n038\0"), "Unexpected DEX version")
    return {
        "dex_sha256": digest(dex),
        "dex_size": len(dex),
        "dex_classes": int.from_bytes(dex[96:100], "little"),
        "different": sorted(k for k, value in built.items() if value != official[k]),
        "matching": sum(value == official[k] for k, value in built.items()),
    }


def audit(inputs, sdk, jdk17, jdk21):
    sdk, jdk17, jdk21 = sdk.resolve(), jdk17.resolve(), jdk21.resolve()
    tools = sdk / "build-tools/37.0.0"
    platform37 = sdk / "platforms/android-37.0/android.jar"
    require(
        file_sha(platform37) == "bf1b4387cc7ca94fc6ef684f040d9d16fbf16248e181819f020736ea2053f177",
        "Expected API 37.0 revision 2",
    )
    with tempfile.TemporaryDirectory(prefix="milin-console-") as folder:
        root = Path(folder).resolve()
        env = {"PATH": os.defpath, "HOME": folder, "TMPDIR": folder, "LC_ALL": "C"}

        def run(*cmd, cwd=root):
            if Path(cmd[0]).name in ("java", "javac"):
                prefix = "-J" if Path(cmd[0]).name == "javac" else ""
                cmd = (cmd[0], prefix + "-XX:-UsePerfData", prefix + "-Djava.io.tmpdir=" + folder, *cmd[1:])
            p = subprocess.run(cmd, cwd=cwd, env=env, text=True, capture_output=True, timeout=90)
            require(p.returncode == 0, f"{Path(cmd[0]).name} exited {p.returncode}")
            return p.stdout

        for name in PINS:
            data = checked(inputs / name, name)
            if name == ARCHIVE:
                stage(data, root)
            else:
                (root / name).write_bytes(data)
        versions = [run(j / "bin/javac", "-version").strip() for j in (jdk17, jdk21)]
        require(
            versions[0] == "javac 17.0.2" and versions[1].startswith("javac 21."),
            "Expected JDK 17.0.2 and 21",
        )
        release = inspect_apk(run, tools, jdk21 / "bin/java", root / CURRENT, "1.0.1", 5)
        previous = inspect_apk(run, tools, jdk21 / "bin/java", root / PREVIOUS, "1.0", 4)
        official = entries(root / CURRENT)
        require(all((root / f).read_bytes() == official[f] for f in SCRIPTS), "Bundled script mismatch")
        manifest = json.loads(official[EXTRA])
        prior = json.loads(entries(root / PREVIOUS)[EXTRA])
        changes = sorted(k for k in manifest.keys() | prior.keys() if manifest.get(k) != prior.get(k))
        require(
            changes == ["cloud_123_share_url"] and manifest["version"] == "1.0", "Delivery metadata changed"
        )
        rows = {}
        for mode in ("sdk37", "jdk17", "match"):
            modern = mode == "sdk37"
            result = compile_apk(
                run,
                root,
                tools,
                jdk21 if modern else jdk17,
                platform37 if modern else root / "android-36.jar",
                tools / "lib/d8.jar" if modern else root / "d8-35.jar",
                mode,
            )
            rows[mode] = compare(entries(result), official)
            if modern:

                def tree(apk):
                    raw = run(tools / "aapt2", "dump", "xmltree", apk, "--file", "AndroidManifest.xml")
                    return [
                        s
                        for s in raw.splitlines()
                        if "compileSdkVersion" not in s and "platformBuildVersion" not in s
                    ]

                require(tree(result) == tree(root / CURRENT), "Manifest changed beyond platform versions")
        return {
            "schema": 1,
            "commit": REVISION,
            "inputs": PINS,
            "javac": versions,
            "signed": release,
            "previous": previous,
            "changed_release_keys": changes,
            "payload_version": manifest["version"],
            "official_entries": {name: digest(data) for name, data in official.items()},
            "runs": rows,
        }
