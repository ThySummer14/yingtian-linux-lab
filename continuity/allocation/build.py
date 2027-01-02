"""Pinned metal2vulkan runtime builds. All changes live under the caller's temporary directory."""

import hashlib
import os
import shutil
import struct
import subprocess
import tarfile
from pathlib import Path

from continuity.heap.sources import ARCHIVES, DELTA, HEAD, OFFICIAL, checked, read_archive

HERE = Path(__file__).resolve().parent
LOCK = HERE.parents[1] / "idroid/phase2/locks/metal2vulkan.lock"
PARENT = "cbbd0319d09d1d1a7431fda25e5653d49c6e210e"
REVISIONS = {"parent": PARENT, "pr5409": HEAD, "v0.15.2": OFFICIAL}
TEXTURE_SHA = {
    "parent": "4ae1778d6e82ad35500eeef23e087399cc3ae8e5cf950bbc970b83b02ac76c5c",
    "pr5409": "3c0d0f46d55552e7efc9e5519fe6c0f03aedc92e737f82dca6721fd8b7491401",
    "v0.15.2": "c7bb62540bebe1c4bdd6cbc258a6432b40bcb6502748d986288afa15339634c6",
}
KEY = "metal2vulkan"
PREFIX = "gpu/patches/metal2vulkan/"


def series(inputs):
    patches = read_archive(inputs, "idroid")
    names = patches[PREFIX + "series"].decode().splitlines()
    shared, extra, digest, series_digest = DELTA[KEY]
    parent = names[:shared]
    checked(("\n".join([*parent, extra]) + "\n").encode(), series_digest, "PR series")
    patches[PREFIX + extra] = checked((inputs / extra).read_bytes(), digest, extra)
    choices = {"parent": parent, "pr5409": [*parent, extra], "v0.15.2": names}
    return {k: [patches[PREFIX + name] for name in v] for k, v in choices.items()}


def env_for(root):
    return {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(root / "home"),
        "TMPDIR": str(root / "tmp"),
        "CLANG_MODULE_CACHE_PATH": str(root / "tmp/clang"),
        "GIT_CEILING_DIRECTORIES": str(root),
        "GIT_CONFIG_NOSYSTEM": "1",
        "CARGO_HOME": str(root / "cargo"),
        "CARGO_NET_OFFLINE": "true",
        "CARGO_INCREMENTAL": "0",
        "CARGO_PROFILE_DEV_DEBUG": "0",
        "CARGO_PROFILE_DEV_CODEGEN_UNITS": "2",
        "CARGO_BUILD_JOBS": "2",
        "RUSTC_WRAPPER": "",
        "RUSTFLAGS": "-Zthreads=1",
        "LC_ALL": "C",
    }


def prepare(inputs, root, key, patches):
    _, revision, digest = ARCHIVES[KEY]
    archive = inputs / (KEY + ".tar.gz")
    dest = root / key
    dest.mkdir()
    with archive.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError("Unexpected metal2vulkan archive")
        f.seek(0)
        with tarfile.open(fileobj=f, mode="r|gz") as tar:
            tar.extractall(dest, filter="data")
    src = dest / f"{KEY}-{revision}"
    for patch in patches:
        subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-"],
            cwd=src,
            env=env_for(root),
            input=patch,
            check=True,
            timeout=30,
        )
    lock = checked(
        LOCK.read_bytes(), "8b67588dac52d2aad8bfd8dff3a7b2e0f2b9db6760bb9a66ff8a4324c8a4bd76", "lock"
    )
    (src / "Cargo.lock").write_bytes(lock)
    return src


def instrument(src, key):
    crate = src / "crates/metal2vulkan-runtime"
    tex = crate / "src/texture.rs"
    text = checked(tex.read_bytes(), TEXTURE_SHA[key], "texture.rs").decode()
    # Keep real requirements for every VkMemoryAllocateInfo and vkBindImageMemory.
    query = "let (own, dedicated) = image_requirements(core, descriptor, &shape, &plan);"
    route = "let source = self.heap_source(descriptor, heap, offset)?;"
    own = "own: dedicated.requires_dedicated_allocation != vk::FALSE,"
    bound = '.map_err(Error::vulkan("vkBindImageMemory"))?;'
    hooks = [
        (query, query + "\nlet (own, dedicated) = observed::size(core, descriptor, own, dedicated);", 1),
        (route, route + "\nobserved::source(descriptor, &source);", 2),
        (own, own[:-1] + " || observed::force_own(d),", 1),
        (bound, bound + "\nobserved::bound(d, &backing, requirements.size);", 1),
    ]
    for anchor, replacement, count in hooks:
        if text.count(anchor) != count:
            raise ValueError("Changed hook site: " + anchor)
        text = text.replace(anchor, replacement)
    tex.write_text(text + '\nmod observed { include!("observed.rs"); }\n')
    shutil.copyfile(HERE / "observed.rs", crate / "src/observed.rs")
    with (crate / "Cargo.toml").open("a") as out:
        out.write('\n[[bin]]\nname="lab-heap"\npath="src/lab.rs"\n')
    query_name = ("logical_" if key == "pr5409" else "") + "heap_texture_size_and_align"
    main = (HERE / "lab.rs").read_text().replace("DEVICE_QUERY", query_name).replace("LAB_REV", key)
    (crate / "src/lab.rs").write_text(main)


def build(root, src):
    target = src.parent / "target"
    args = [
        "cargo",
        "build",
        "--offline",
        "--locked",
        "-j2",
        "--target-dir",
        str(target),
        "--manifest-path",
        str(src / "Cargo.toml"),
        "-p",
        "metal2vulkan-runtime",
        "--bin",
        "lab-heap",
    ]
    subprocess.run(args, cwd=root, env=env_for(root), check=True, timeout=600)
    return target / "debug/lab-heap"


def compile_shader(root):
    air = root / "overlay.air"
    subprocess.run(
        ["xcrun", "--sdk", "macosx", "metal", "-c", str(HERE / "overlay.metal"), "-o", str(air)],
        cwd=root,
        env=env_for(root),
        check=True,
        timeout=60,
    )
    raw = air.read_bytes()
    if raw.startswith(b"\xde\xc0\x17\x0b"):
        offset, size = struct.unpack_from("<II", raw, 8)
        if offset + size > len(raw):
            raise ValueError("Short AIR wrapper")
        raw = raw[offset : offset + size]
    if not raw.startswith(b"BC\xc0\xde"):
        raise ValueError("Metal compiler did not produce AIR bitcode")
    output = root / "overlay.bc"
    output.write_bytes(raw)
    return output


def private_build(root, key, patches, inputs):
    src = prepare(inputs, root, key, patches)
    instrument(src, key)
    return build(root, src)
