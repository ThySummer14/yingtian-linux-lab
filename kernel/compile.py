"""Build a pinned upstream kernel inside a disposable ARM64 Linux VM."""
import argparse
import io
from pathlib import Path
import json
import subprocess
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vm"))
from build import WORK, VM, LOCK, sha256, check, initramfs, validate_artifacts, arch_mirrors
from run import boot, blank_file, acceleration


HERE = Path(__file__).resolve().parent


def make_initrd(result):
    deb = next(f for f in LOCK["debian"] if "busybox-static_" in f)
    path = WORK / "debian" / Path(deb).name
    check((path, LOCK["debian"][deb], []))
    data = subprocess.check_output(["bsdtar", "-xOf", str(path), "data.tar.xz"])
    busybox = subprocess.check_output(["bsdtar", "-xOf", "-", "./usr/bin/busybox"], input=data)
    init = (HERE.parent / "vm/guest/init").read_bytes().replace(b"@DRIVERS@", b"")
    initramfs({"busybox": busybox, "init": init}, result / "initramfs.gz")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--no-vt", action="store_true", help="build a separate kernel with CONFIG_VT=n")
    parser.add_argument("--suspend", action="store_true", help="no-VT kernel with suspend-to-idle and an RTC alarm")
    parser.add_argument("--udmabuf", action="store_true", help="use the suspend configuration plus CONFIG_UDMABUF")
    opts = parser.parse_args()
    if opts.udmabuf:
        opts.suspend = True
    if opts.suspend:
        opts.no_vt = True
    accel = acceleration()
    validate_artifacts(VM)
    cfg = json.loads((HERE / "inputs.json").read_text())
    root = WORK / "kernel"
    root.mkdir(parents=True, exist_ok=True)
    src = root / Path(cfg["source"]).name
    check((src, cfg["sha256"], [cfg["source"].replace(
        "cdn.kernel.org/pub/linux/kernel", "mirrors.tuna.tsinghua.edu.cn/kernel"), cfg["source"]]), opts.fetch)
    run = Path(tempfile.mkdtemp(prefix="compile-", dir=root))
    print(run, flush=True)
    with tarfile.open(run / "input.tar", "w", format=tarfile.GNU_FORMAT) as t:
        t.add(HERE / "build-guest.sh", arcname="guest/start.sh")
        t.add(HERE / "make.sh", arcname="guest/make.sh")
        fragment = (HERE / "virt.config").read_text()
        if opts.no_vt:
            fragment = (fragment.replace('CONFIG_VT=y', 'CONFIG_VT=n')
                        .replace('CONFIG_FRAMEBUFFER_CONSOLE=y', 'CONFIG_FRAMEBUFFER_CONSOLE=n')
                        .replace('-yingtian-lab-virt"', '-yingtian-lab-novt"'))
        if opts.suspend:
            fragment = fragment.replace('-yingtian-lab-novt"', '-yingtian-lab-suspend"')
            fragment += "\n" + (HERE / "suspend.config").read_text()
            if opts.udmabuf:
                fragment += "\nCONFIG_UDMABUF=y\n"
        entry = tarfile.TarInfo("guest/virt.config")
        entry.size = len(fragment.encode())
        t.addfile(entry, io.BytesIO(fragment.encode()))
        for name, digest in cfg["packages"].items():
            path = WORK / "arch/files" / Path(name).name
            check((path, digest, arch_mirrors(name)), opts.fetch)
            t.add(path, arcname="deps/" + path.name)
        t.add(src, arcname="linux.tar.xz")
    blank_file(run / "home.img", 5120)
    boot(run, "compile", accel, 3600, image_dir=VM, output_mib=128)
    for own in ("home.img", "input.tar"):
        (run / own).unlink()
    target = "result-novt" if opts.no_vt else "result"
    if opts.suspend:
        target = "result-udmabuf" if opts.udmabuf else "result-suspend"
    result = root / target
    result.mkdir(exist_ok=True)
    with tarfile.open(run / "compile.tar") as tar:
        for name in ("Image", "virt.generated.config", "compile.log", "xring-direct-hits.txt"):
            member = tar.getmember("./" + name)
            if not member.isfile() or member.size > 96 * 1024 * 1024:
                raise ValueError(name)
            data = tar.extractfile(member).read()
            if name == "Image" and data[56:60] != b"ARM\x64":
                raise ValueError("Missing arm64 Image header")
            (result / name).write_bytes(data)
    final = (result / "virt.generated.config").read_text().splitlines()
    if ("CONFIG_VT=y" in final) == opts.no_vt:
        raise ValueError("Requested virtual terminal setting not honored")
    if opts.suspend and not {"CONFIG_SUSPEND=y", "CONFIG_PM_SLEEP=y", "CONFIG_RTC_INTF_SYSFS=y"}.issubset(final):
        raise ValueError("Missing suspend or RTC interface")
    if opts.suspend and ("CONFIG_UDMABUF=y" in final) != opts.udmabuf:
        raise ValueError("Unexpected buffer-sharing configuration")
    make_initrd(result)
    report = {key: sha256(result / key) for key in ("Image", "initramfs.gz", "virt.generated.config")}
    report.update(version=cfg["version"], compiler="GCC inside aarch64 virt", target="QEMU virt")
    (result / "kernel.json").write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
