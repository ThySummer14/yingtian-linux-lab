"""Use the existing isolated, networkless ARM64 compiler VM and retain text metadata only."""

import io
import re
import sys
import tarfile
import tempfile
from pathlib import Path

from continuity.board.drivers import LINUX
from deploy.common import read_json, require

from . import sources, syscore


HERE = Path(__file__).resolve().parent


def add_bytes(archive, name, data):
    entry = tarfile.TarInfo(name)
    entry.size = len(data)
    entry.mode = 0o644
    archive.addfile(entry, io.BytesIO(data))


def read_logs(path):
    result = {}
    with tarfile.open(path, "r:") as archive:
        for entry in archive:
            if entry.isdir() and entry.name == ".":
                continue
            require(
                entry.isfile()
                and re.fullmatch(r"\./[a-zA-Z0-9_.-]+\.(log|txt|nm|header|config)", entry.name)
                and entry.size < 2**21
                and entry.name[2:] not in result,
                "构建客体返回了异常记录。",
            )
            result[entry.name[2:]] = archive.extractfile(entry).read().decode()
    return result


def compile_linux(work, vendor):
    # vm/run.py uses the original project-local 'build' import.
    from vm import build

    sys.path.insert(0, str(build.HERE))
    try:
        from vm import run
    finally:
        sys.path.pop(0)
    require(run.VM == build.VM, "实验 VM 路径不一致。")
    kernel = build.HERE.parent / "kernel"
    cfg = read_json(kernel / "inputs.json")
    require(cfg["version"] == "6.18.71" and cfg["sha256"] == LINUX, "需要固定 Linux 6.18.71。")
    accel = run.acceleration()
    build.validate_artifacts(build.VM)
    src = build.WORK / "kernel" / Path(cfg["source"]).name
    build.check((src, LINUX, []))
    with tempfile.TemporaryDirectory(prefix="bringup-", dir=work) as folder:
        private = Path(folder).resolve()
        with tarfile.open(private / "input.tar", "w", format=tarfile.GNU_FORMAT) as archive:
            for name, digest in cfg["packages"].items():
                package = build.WORK / "arch/files" / Path(name).name
                build.check((package, digest, []))
                archive.add(package, arcname="deps/" + package.name, recursive=False)
            archive.add(src, arcname="linux.tar.xz", recursive=False)
            add_bytes(archive, "guest/start.sh", (kernel / "build-guest.sh").read_bytes())
            add_bytes(archive, "guest/make.sh", (HERE / "make.sh").read_bytes())
            add_bytes(archive, "guest/virt.config", (HERE / "kernel.config").read_bytes())
            for name, data in vendor.items():
                add_bytes(archive, "vendor/" + name, data)
            for name, data in syscore.replacements(vendor).items():
                add_bytes(archive, "changes/" + name, data)
            intermediate = syscore.guard(vendor["drivers/pm_comm/pm_comm.c"], "linux/wakeup_reason.h")
            add_bytes(archive, "intermediate/pm_comm.c", intermediate)
            add_bytes(archive, "guest/serial.Kbuild", sources.root_build(sources.SERIAL))
        run.blank_file(private / "home.img", 5120)
        try:
            run.boot(private, "compile", accel, 1800, image_dir=build.VM, output_mib=8)
        except SystemExit:
            raise ValueError("编译 VM 未产出完整结果。请核对依赖、内存和运行环境。") from None
        return read_logs(private / "compile.tar")
