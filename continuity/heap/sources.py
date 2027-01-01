"""Reconstruct only the files used by this experiment, without running upstream build scripts."""

import hashlib
import io
import os
import shutil
import subprocess
import tarfile

OFFICIAL = "416b5ad430f1c04372f9f898c2e93a744d14bb53"
HEAD = "fe8aa808880ce4274829775bb6dc4c1706758d42"
ARCHIVES = {
    "idroid": (
        "tiann/iDroid",
        OFFICIAL,
        "a217e8f073f54ac78830506f913cfe46e2727d4dee701953f36029bc14e762be",
    ),
    "metal2vulkan": (
        "steelbrain/metal2vulkan",
        "9d1c797cecca18753654ff53e7e088c65bd083f1",
        "81d46ba3ed7cd4d43accab487a35321ca2358a42a46cecdaa0799f07086ad836",
    ),
    "reims-vgpu": (
        "steelbrain/reims-vgpu",
        "54088c083375e137b27a1cc341d1333e0948c391",
        "4bad5c475aaa24264a6e463b1a575d8e7cdbd2326ef102816fe8ad20dec3612b",
    ),
}
# Each PR series shares a verified prefix with the release, then appends exactly one patch.
DELTA = {
    "metal2vulkan": (
        108,
        "Runtime-give-unfit-Private-heap-textures-separate-ba.patch",
        "de59243bd2cf96839a516ed46ebbfc24044da5b7415a6655d7abd9e7e99fd532",
        "644561ff3a8ef3fdae7722e77d195df9c3e6f00b28fa1e5f36ae7b014010714c",
    ),
    "reims-vgpu": (
        68,
        "bundle-cache-heap-texture-size-refusals-and-keep-IPC.patch",
        "85af5c3d2ca6f8bd1f5f969270ce1ddbb211405347aa1fad464c46ce1f81410e",
        "fba4100f5c3e1081ac754abeeae835c2fd251d68f6272b5242fae292bc189def",
    ),
}
RUNTIME = "crates/metal2vulkan-runtime/src/"
GUEST = "guest/bundle/"
WIRE = "crates/reims-vgpu-graphics/include/reims_graphics_wire.h"
PLATFORM = "crates/reims-vgpu-vulkan/src/rt_platform/device.rs"
PLACED = "crates/reims-vgpu-vulkan/src/rt_platform/texture.rs"
DECODE = "crates/reims-vgpu/src/graphics/decode/mod.rs"
CPP = ("RgfxSerializer", "RgfxObjectModel", "RgfxRingWriter", "RgfxLog")
HEADERS = (
    *CPP,
    "RgfxLogOnce",
    "RgfxIcbSlotTable",
    "RgfxCaps",
    "RgfxKnownPipelines",
    "RgfxOwedTakes",
    "RgfxRingRoomEvents",
)
FILES = {
    "metal2vulkan": {RUNTIME + f + ".rs" for f in ("texture", "device", "places")},
    "reims-vgpu": {
        WIRE,
        PLATFORM,
        PLACED,
        DECODE,
        GUEST + "tests/serializer_tests.cpp",
        GUEST + "tests/rgfx_test_ring.hpp",
        *(GUEST + "src/" + f + ".hpp" for f in HEADERS),
        *(GUEST + "src/" + f + ".cpp" for f in CPP),
    },
}


def urls():
    for key, (repo, rev, _) in ARCHIVES.items():
        print(f"{key}.tar.gz https://codeload.github.com/{repo}/tar.gz/{rev}")
    for key, (_, name, _, _) in DELTA.items():
        print(f"{name} https://api.github.com/repos/tiann/iDroid/contents/gpu/patches/{key}/{name}?ref={HEAD}")


def checked(data, digest, name):
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Wrong source digest: {name}")
    return data


def read_archive(inputs, key):
    repo, rev, digest = ARCHIVES[key]
    data = checked((inputs / (key + ".tar.gz")).read_bytes(), digest, key)
    prefix = repo.split("/")[-1] + "-" + rev + "/"
    out = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as tar:
        for member in tar:
            name = member.name.removeprefix(prefix)
            if not member.isfile() or name == member.name:
                continue
            if name in FILES.get(key, ()) or (key == "idroid" and name.startswith("gpu/patches/")):
                out[name] = tar.extractfile(member).read()
    if key in FILES and out.keys() != FILES[key]:
        raise ValueError(f"Incomplete archive: {key}")
    return out


def command(root, args, *, data=None):
    env = {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(root),
        "TMPDIR": str(root),
        "LC_ALL": "C",
        "GIT_CEILING_DIRECTORIES": str(root.parent),
        "GIT_CONFIG_NOSYSTEM": "1",
        "CLANG_MODULE_CACHE_PATH": str(root / "clang-cache"),
    }
    return subprocess.run(
        args, cwd=root, env=env, input=data, check=True, timeout=90, stdout=subprocess.PIPE
    ).stdout.decode()


def apply(root, key, patches):
    paths = sorted(FILES[key])
    targets = tuple(f"diff --git a/{name} ".encode() for name in paths)
    for patch in patches:
        if any(line.startswith(targets) for line in patch.splitlines()):
            command(
                root,
                ["git", "apply", "--whitespace=nowarn", *("--include=" + n for n in paths), "-"],
                data=patch,
            )


def materialize(inputs, scratch):
    """Generate a common parent and two branches. Never write to the supplied inputs."""
    patches = read_archive(inputs, "idroid")
    base, pr, official = (scratch / n for n in ("parent", "pr5409", "v0.15.2"))
    tails = {}
    for key, (shared, name, digest, series_digest) in DELTA.items():
        for path, payload in read_archive(inputs, key).items():
            dest = base / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(payload)
        prefix = f"gpu/patches/{key}/"
        series = patches[prefix + "series"].decode().splitlines()
        parent = series[:shared]
        checked(("\n".join([*parent, name]) + "\n").encode(), series_digest, key + "/series")
        apply(base, key, (patches[prefix + n] for n in parent))
        tails[key] = (
            checked((inputs / name).read_bytes(), digest, name),
            [patches[prefix + n] for n in series[shared:]],
        )
    for target in (pr, official):
        shutil.copytree(base, target)
    for key, (patch, released) in tails.items():
        apply(pr, key, [patch])
        apply(official, key, released)
    return (base, pr, official)
