"""Compare the pinned public Android release with the original phase-two inventory."""

import argparse
import hashlib
import io
import re
import sys
import tempfile
import zipfile
from pathlib import Path

from deploy import assets
from deploy.common import json_text, publish, read_json, require

BASE = Path(__file__).resolve().parents[2] / "idroid/phase2"
CLIENTS = {
    "mac": "assets/gpu-mac/reims-graphics.bundle/Contents/MacOS/reims-graphics",
    "mobile": "assets/gpu/reims-graphics.bundle/reims-graphics",
}


def check(report):
    """Recheck relationships without the Android SDK or either APK."""
    ref = read_json(BASE / "reports/apk.json")
    item = assets.CATALOG["idroid"]
    app = report["app"]
    require(
        report["tag"] == item["tag"] == "v" + app["versionName"]
        and report["asset_id"] == item["asset"]
        and report["url"] == assets.urls(item)[0]
        and report["size"] == item["size"]
        and report["sha256"] == item["sha256"]
        and report["certificate"] == item["certificate"]
        and report["schemes"] == ["v2", "v3"]
        and report["zipalign_16k"] is True
        and app["name"] == item["package"]
        and app["versionCode"] == str(item["version_code"])
        and app["minSdkVersion"] == "26"
        and app["targetSdkVersion"] == "37",
        "release metadata differs",
    )
    for name in ("client", "libraries"):
        require(report[name].keys() == ref[name].keys(), "set of ARM64 objects changed")
        for key, obj in report[name].items():
            require(re.fullmatch("[a-f0-9]{64}", obj["sha256"]), "invalid file digest")
            require(
                obj["same_as_0151"] is (obj["sha256"] == ref[name][key]["sha256"]),
                "incorrect comparison with v0.15.1",
            )
            if name == "libraries":
                require(obj["min_alignment"] >= 16384 and obj["congruent16k"] is True, "ELF alignment")
            else:
                require(obj["arch"] == ref[name][key]["arch"], "client architecture changed")


def inspect(cache):
    # Keep the SDK and NDK out of the portable program and offline verifier.
    sys.path.insert(0, str(BASE))
    try:
        from graphics_build import elf
        from panel_build import FULL_JDK, SDK, W, run
    finally:
        sys.path.pop(0)
    tools = SDK / "build-tools/37.0.0"
    ref = read_json(BASE / "reports/apk.json")
    item = assets.CATALOG["idroid"]
    data = assets.read(cache, "idroid")
    libraries = {}
    clients = {}
    with tempfile.TemporaryDirectory(dir=W / "tmp") as work:
        path = Path(work) / item["name"]
        path.write_bytes(data)
        _, output = run(
            ["sh", tools / "apksigner", "verify", "--verbose", "--print-certs", path],
            extra={"JAVA_HOME": FULL_JDK},
        )
        schemes = re.findall(r"Verified using (v[\d.]+) scheme .*?: true", output)
        (certificate,) = set(re.findall(r"certificate SHA-256 digest:\s*([a-f0-9]{64})\b", output))
        run([tools / "zipalign", "-c", "-P", "16", "4", path])
        _, badge = run([tools / "aapt2", "dump", "badging", path])
        app = dict(re.findall(r"([A-Za-z]+)='([^']*)'", badge.splitlines()[0]))
        app.update(re.findall(r"^(minSdkVersion|targetSdkVersion):'(\d+)'", badge, re.MULTILINE))
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
            require(len(set(names)) == len(names), "ambiguous ZIP")
            for member in names:
                if not re.fullmatch(r"lib/arm64-v8a/[A-Za-z0-9._-]+\.so", member):
                    continue
                dest = Path(work) / Path(member).name
                dest.write_bytes(archive.read(member))
                attrs = elf(dest)
                libraries[dest.name] = {k: attrs[k] for k in ("sha256", "min_alignment", "congruent16k")}
            for label, member in CLIENTS.items():
                dest = Path(work) / label
                blob = archive.read(member)
                dest.write_bytes(blob)
                clients[label] = {
                    "arch": run(["lipo", "-archs", dest])[1].split(),
                    "sha256": hashlib.sha256(blob).hexdigest(),
                }
    for category, values in (("libraries", libraries), ("client", clients)):
        for key, row in values.items():
            row["same_as_0151"] = row["sha256"] == ref[category][key]["sha256"]
    report = {
        "tag": item["tag"],
        "url": assets.urls(item)[0],
        "asset_id": item["asset"],
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "schemes": schemes,
        "certificate": certificate,
        "app": app,
        "zipalign_16k": True,
        "libraries": libraries,
        "client": clients,
    }
    check(report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cache", type=Path, default=assets.DEFAULT_CACHE)
    p.add_argument("--save", type=Path)
    options = p.parse_args()
    result = inspect(options.cache)
    if options.save:
        publish(options.save, json_text(result))
    else:
        expected = read_json(Path(__file__).resolve().parents[1] / "evidence/idroid-release.json")
        require(result == expected, "inspected inventory differs from saved result")
    print("Verified", result["tag"], "libraries", len(result["libraries"]), "clients", len(result["client"]))
