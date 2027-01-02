"""Rebuild the two pinned guest trees and select the tested methods without shipping them."""

import hashlib
import os
import re
import shutil
import subprocess
import tarfile
from pathlib import Path

from continuity.heap.sources import ARCHIVES, checked

HEAD = "8adfd849c9955a5249e666018f68f7fea1a560fc"
PARENT = "6f3c0a6fb2c441aaaad75e03e4f7aa39dda46127"
PATCH = "Order-reads-of-private-IOSurface-copies-after-write-.patch"
PATCH_SHA = "5de9e5d2348529267b9683f424be672fb80dfc4092a1d159fcdbe225267bea62"
PREFIX = "gpu/patches/reims-vgpu/"
BUNDLE = "guest/bundle/src/"
WIRE = "crates/reims-vgpu-graphics/include/"
SUBSET = (BUNDLE, WIRE, "guest/kext/src/", "guest/kext/tests/")
HOST = "gpu/host/gpu-host.cpp"
HERE = Path(__file__).resolve().parent


def run(cmd, cwd):
    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(cwd),
        "TMPDIR": str(cwd),
        "CLANG_MODULE_CACHE_PATH": str(cwd / "clang"),
        "GIT_CEILING_DIRECTORIES": str(cwd.parent),
        "GIT_CONFIG_NOSYSTEM": "1",
        "LC_ALL": "C",
    }
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, check=True, timeout=75)


def extract(inputs, key, dest, wanted):
    with (inputs / (key + ".tar.gz")).open("rb") as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != ARCHIVES[key][2]:
            raise ValueError("Unexpected source archive " + key)
        src.seek(0)
        with tarfile.open(fileobj=src, mode="r|gz") as tar:
            for m in tar:
                name = m.name.partition("/")[2]
                if m.isfile() and name.startswith(wanted):
                    out = dest / name
                    if not out.resolve().is_relative_to(dest):
                        raise ValueError("Unexpected member")
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(tar.extractfile(m).read())


def stage(inputs, work):
    base, candidate = work / "parent", work / "pr6343"
    extract(inputs, "idroid", work, (HOST, PREFIX, "kernel/gpu.cpp"))
    extract(inputs, "reims-vgpu", base, SUBSET)
    series = (work / PREFIX / "series").read_text().splitlines()
    # The sole subsequent release patch renames the tensor error domain.
    tail = work / PREFIX / series[-1]
    if any(n in tail.read_text() for n in ("RgfxIOSurface", "RgfxRegion", "RgfxUserClientABI")):
        raise ValueError("Release tail changed the private copy path")
    checked(
        ("\n".join([*series[:-1], PATCH]) + "\n").encode(),
        "05279ae1834be730809a85333c206eb8aafd1645d51abc4e3ba8082cf1499987",
        "PR series",
    )
    opts = ["git", "apply", "--whitespace=nowarn", *["--include=" + p + "*" for p in SUBSET]]
    for name in series[:-1]:
        run([*opts, str(work / PREFIX / name)], base)
    shutil.copytree(base, candidate)
    patch = work / PATCH
    patch.write_bytes(checked((inputs / PATCH).read_bytes(), PATCH_SHA, PATCH))
    run([*opts, str(patch)], candidate)
    return base, candidate


def part(s, pattern):
    matches = list(re.finditer(pattern, s, re.M | re.S))
    if len(matches) != 1:
        raise ValueError(f"Source marker {pattern!r} had {len(matches)} matches")
    return matches[0].group()


def fragments(root, patched):
    bundle = root / BUNDLE
    mm = (bundle / "RgfxIOSurface.mm").read_text()
    region = (bundle / "RgfxRegion.cpp").read_text()
    device = (bundle / "RgfxMetalDevice.mm").read_text()
    commands = (bundle / "RgfxCommandObjects.mm").read_text()
    host = (root.parent / HOST).read_text()
    kernel = (root.parent / "kernel/gpu.cpp").read_text()
    shared = (root / "guest/kext/src/RgfxSharedTextureNames.hpp").read_text()
    # Evaluate the real host's feature expression with all of its optional inputs set.
    features = part(
        host, r"out\[1\] = kRgfxKextFeatureZeroedBlocks.*?rgfxShtexKextWord\(out\[1\], features_ext_\);"
    )
    batch = part(host, r"const uint64_t batch_features_ = .*?;")
    helper = part(shared, r"^inline uint64_t rgfxShtexKextWord\(.*?^}")
    if "kRgfxAccelMethodPrivateSurface" in host or "0x10d" in host.lower():
        raise ValueError("Recheck surface support")
    part(kernel, r"case kRgfxSelFeatures:\s+[^{}]+?out\[1\] = 0;")
    (root / "features.inc").write_text(batch + "\n" + features)
    (root / "shared.inc").write_text(helper)
    if patched:
        gate = part(
            device,
            r"if \(\(_caps\.kextFeatures\(\) & kRgfxKextFeaturePrivateSurfaceSync\).*?setPrivateSurfaceSource\(.*?\);",
        )
        (root / "gate.inc").write_text(gate)
        part(
            commands,
            r"rgfxIOSurfaceWriteBack\(_surfaceWrites, success\);\s+rgfxIOSurfaceTrackPrivateWrites\([^;]+false\);",
        )
    components = [
        part(region, r"^RgfxRegion::RgfxRegion\(.*?^}"),
        part(region, r"^bool RgfxRegion::surfaceSeeds\(.*?^}"),
        *(
            part(mm, rf"^struct {name} \{{.*?^}};")
            for name in ("PlaneShape", "ShadowPlane", "RgfxSurfaceHeader", "SyncedWrite", "CopyCount")
        ),
        part(mm, r"^uint8_t \*planeBase\(.*?^}"),
        part(mm, r"^class ViewLock \{.*?^};"),
        part(mm, r"^IOReturn lockSurface\(.*?^}"),
        part(mm, r"^class CopyWriteLock \{.*?^};"),
        part(mm, r"^class PrivateSurfaceCopy \{.*?^};") if patched else "",
    ]
    fields = part(mm, r"^struct RgfxSurfaceShadow \{.*?(?=^\s*~RgfxSurfaceShadow\(\);)")
    selected = {
        "surface",
        "surfaceId",
        "planes",
        "block",
        "region",
        "lock",
        "shared",
        "inPlace",
        "beside",
        "serial",
        "header",
        "seed",
        "ownWrite",
    }
    definitions = [
        line
        for line in fields.splitlines()
        if any(re.search(rf"\b{name}\s*(?:= [^;]+)?;", line.partition("//")[0]) for name in selected)
    ]
    if len(definitions) != len(selected):
        raise ValueError("Shadow layout changed")
    (root / "types.inc").write_text("\n".join(components))
    start = r"RgfxRegion \*privateSync\(" if patched else r"void upload\("
    shadow = [
        "struct RgfxSurfaceShadow {",
        *definitions,
        part(mm, r"^\tuint8_t \*copy\(\) const \{[^\n]+"),
        part(mm, r"^\tuint64_t planeBytes\(\) const.*?^\t}"),
        part(mm, r"^\tbool syncedSeed\(.*?^\tbool changed\(\) const [^\n]+"),
        part(mm, r"^\t" + start + r".*?^\tstatic void copyRows\(.*?^\t}"),
        "};",
        part(mm, r"^bool rgfxIOSurfaceTrackPrivateWrites\(.*?^}") if patched else "",
        part(mm, r"^void rgfxIOSurfaceWriteBack\(.*?^}"),
    ]
    (root / "copies.inc").write_text("\n".join(shadow))
