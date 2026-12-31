"""Build a Linux arm64 guest without executing package scripts or mounting images on macOS."""
import argparse
import concurrent.futures
import copy
import gzip
import hashlib
import json
import lzma
from pathlib import Path, PurePosixPath
import re
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
WORK = HERE.parent / ".work"
VM = WORK / "vm"
LOCK = json.loads((HERE / "inputs.lock.json").read_text())
REFRESH = json.loads((HERE.parent / "third_party/omarchy/refresh.json").read_text())


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(data)
    return digest.hexdigest()


def arch_mirrors(name):
    return ["https://" + site + "/aarch64/" + name for site in (
        "arm-mirror.omarchy.org", "de3.mirror.archlinuxarm.org",
        "mirrors.tuna.tsinghua.edu.cn/archlinuxarm", "mirrors.ustc.edu.cn/archlinuxarm")]


def plugin_inputs():
    info = json.loads((HERE.parent / "plugin/inputs.json").read_text())
    for repo, rev in info["commits"].items():
        name = repo.split("/")[1] + ".tar.gz"
        yield WORK / "plugins" / name, info["sources"][name], [f"https://codeload.github.com/{repo}/tar.gz/{rev}"]
    for name, digest in info["packages"].items():
        yield WORK / "plugins" / Path(name).name, digest, arch_mirrors(name)


def inputs():
    yield (WORK / "src/omarchy.tar.gz", LOCK["omarchy"]["sha256"],
           ["https://codeload.github.com/omacom/omarchy/tar.gz/" + LOCK["omarchy"]["commit"]])
    yield (HERE.parent / "third_party/omarchy/26041.patch", LOCK["candidate"]["patch_sha256"], [])
    yield (HERE.parent / "third_party/omarchy/26044.patch", REFRESH["patch_sha256"], [])
    for name, digest in LOCK["debian"].items():
        yield (WORK / "debian" / Path(name).name, digest, [
            "https://" + mirror + "/debian/" + name
            for mirror in ["mirrors.tuna.tsinghua.edu.cn", "deb.debian.org"]])
    for name, digest in {**LOCK["edge"], **LOCK["login"]}.items():
        yield (WORK / "repo/packages" / name, digest, [
            "https://pkgs.omarchy." + tld + "/edge/aarch64/" + name for tld in ("org", "cn")])
    for name, digest in LOCK["arch"].items():
        yield WORK / "arch/files" / Path(name).name, digest, arch_mirrors(name)


def check(item, allow_fetch=False):
    path, expected, urls = item
    if path.is_symlink():
        raise ValueError("Refusing symlink: " + str(path))
    if path.is_file():
        if sha256(path) == expected:
            return
        raise ValueError("Unrecognized input, refusing to overwrite: " + str(path))
    if allow_fetch and urls:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".partial")
        if temp.is_symlink():
            raise ValueError(temp)
        for url in urls:
            cmd = ["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                   "--max-time", "1800", "--connect-timeout", "15", "--speed-limit", "1024",
                   "--speed-time", "60", "--retry", "1", "-o", str(temp), url]
            if subprocess.call(cmd) == 0 and sha256(temp) == expected:
                temp.replace(path)
                return
    raise FileNotFoundError("Need pinned file (use --fetch or copy verified cache): " + str(path))


def kernel():
    """Read only the exact Debian files used to boot a virt machine."""
    wanted = ("virtio_blk", "virtio_rng", "jbd2", "mbcache", "crc16", "crc32c_generic", "ext4", "drm",
              "drm_kms_helper", "drm_shmem_helper", "virtio_dma_buf", "virtio_gpu", "virtio_input", "evdev", "uinput")
    files = {}
    for deb in LOCK["debian"]:
        path = WORK / "debian" / Path(deb).name
        with subprocess.Popen(["bsdtar", "-xOf", str(path), "data.tar.xz"], stdout=subprocess.PIPE) as pipe:
            with tarfile.open(fileobj=pipe.stdout, mode="r|xz", bufsize=256*1024) as tf:
                for member in tf:
                    name = member.name.removeprefix("./")
                    if not member.isfile():
                        continue
                    if name == "usr/bin/busybox":
                        files["busybox"] = tf.extractfile(member).read()
                    elif name.startswith("boot/vmlinuz-"):
                        image = tf.extractfile(member).read()
                        if image[56:60] != b"ARM\x64":
                            raise ValueError("Expected an arm64 Image")
                        (VM / "Image").write_bytes(image)
                    elif name.endswith(".ko.xz"):
                        k = Path(name).name.split(".")[0].replace("-", "_")
                        if k in wanted:
                            files[k + ".ko"] = lzma.decompress(tf.extractfile(member).read())
            pipe.stdout.read()
            if pipe.wait():
                raise RuntimeError("Cannot read " + str(path))
    loaded = set()
    for k in wanted:
        data = files[k + ".ko"]
        requires = re.search(b"\0depends=([^\0]*)\0", data).group(1).decode().split(",")
        if any(x.replace("-", "_") not in loaded for x in requires if x):
            raise ValueError("Unexpected module dependencies for " + k)
        loaded.add(k)
    files["init"] = (HERE / "guest/init").read_bytes().replace(b"@DRIVERS@", " ".join(wanted).encode())
    initramfs(files, VM / "initramfs.gz")
    record_artifacts(["Image", "initramfs.gz", "guest/init"], "boot.json")
    print("Kernel and initramfs ready", flush=True)


def record_artifacts(names, manifest):
    info = {name: sha256((HERE if name.startswith("guest/") else VM) / name) for name in names}
    info["inputs.lock.json"] = sha256(HERE / "inputs.lock.json")
    (VM / manifest).write_text(json.dumps(info, indent=2) + "\n")


def validate_artifacts(images):
    checks = [(VM, "base.json", ("arch.tar", "inputs.lock.json"))]
    if images == VM:
        checks.append((VM, "boot.json", ("Image", "initramfs.gz", "guest/init", "inputs.lock.json")))
    else:
        checks.append((images, "kernel.json", ("Image", "initramfs.gz", "virt.generated.config")))
    result = {}
    for root, name, keys in checks:
        manifest = json.loads((root / name).read_text())
        for k in keys:
            path = (HERE if k in ("inputs.lock.json", "guest/init") else root) / k
            if not path.is_file() or path.is_symlink() or sha256(path) != manifest[k]:
                raise ValueError(f"Rebuild changed artifact {k} first")
            result[k] = manifest[k]
    return result


def initramfs(files, path):
    # Linux initramfs supports the small SVR4 newc archive format.
    with gzip.GzipFile(filename=str(path), mode="wb", compresslevel=2, mtime=0) as gz:
        for ino, (name, data) in enumerate(list(files.items()) + [("TRAILER!!!", b"")], 1):
            path = name.encode() + b"\0"
            fields = (ino, 0o100755, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(path), 0)
            header = b"070701" + b"".join(b"%08x" % n for n in fields) + path
            gz.write(header + bytes(-len(header) % 4))
            gz.write(data)
            gz.write(bytes(-len(data) % 4))


def rootfs():
    """Do not expand a Linux filesystem onto case-insensitive APFS."""
    temp = VM / "arch.partial"
    seen = set()
    with tarfile.open(temp, mode="w", format=tarfile.GNU_FORMAT) as out:
        for raw in LOCK["arch"]:
            package = WORK / "arch/files" / Path(raw).name
            with tarfile.open(package, mode="r|*", bufsize=256*1024) as tf:
                for item in tf:
                    name = item.name.removeprefix("./").rstrip("/")
                    if not name or name.startswith(".") or name in seen:
                        continue
                    if PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts:
                        raise ValueError(name)
                    if name.startswith(("usr/share/doc/", "usr/share/man/", "usr/share/locale/",
                                        "usr/share/info/", "usr/share/gtk-doc/", "usr/lib/debug/")):
                        continue
                    if name.endswith((".ttc", ".otc")) and "CJK" in name and "SansCJK-Regular" not in name:
                        continue
                    if not (item.isfile() or item.isdir() or item.islnk() or item.issym()):
                        continue
                    seen.add(name)
                    entry = copy.copy(item)
                    entry.name = name
                    entry.mode &= 0o777  # No set-ID executables in the lab.
                    entry.pax_headers = {}
                    out.addfile(entry, tf.extractfile(item) if item.isfile() else None)
    temp.replace(VM / "arch.tar")
    record_artifacts(["arch.tar"], "base.json")
    print("Arch root archive ready:", len(seen), "paths", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true", help="download missing pinned inputs over HTTPS")
    parser.add_argument("--kernel-only", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--skip-plugin", action="store_true", help="omit the optional Hyprgrass sources and build tools")
    opts = parser.parse_args()
    VM.mkdir(parents=True, exist_ok=True)
    files = [x for x in inputs() if not opts.kernel_only or x[0].name.endswith(".deb")]
    if not (opts.kernel_only or opts.skip_plugin):
        files.extend(plugin_inputs())
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda x: check(x, opts.fetch), files))
    print(len(files), "input hashes verified", flush=True)
    if not opts.verify_only:
        kernel()
        if not opts.kernel_only:
            rootfs()


if __name__ == "__main__":
    main()
