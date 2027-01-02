"""Rebuild selected public O3 trees in a temporary directory. Never run vendor scripts."""

import hashlib
import os
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path

from deploy.common import regular, require

HERE = Path(__file__).resolve().parent
MICODE = "b0fd01e5735d1c276e360a7b68480d9f4309d43c"
INPUTS = "854a10f1ab9964c1eda3a0aba892364e5ac0e4a823b57b1edb20f8dff23ddfcf"
XRING = "172ccb2909c1352cb81f8e34030038b12928eaea"
COMPARISON = "1bfe497bfb3ee9bebfe04e6eebb99b598c55636622c2c9df9954429f64d80c32"
DTS = Path("xring-dts/xring_o3")
BOARDS = {
    "basic": "soc/xring_o3_basic.dts",
    "pad": "overlay/product/pad/pad_q81a/xring_o3_q81a_pad_overlay.dtso",
    "phone": "overlay/product/phone/phone_q18/xring_o3_q18_phone_overlay.dtso",
}
TREES = {
    "basic": "52556a6b661dc87fa4b89b5adaa5917e97f7260986ae9e8dc9c801f5e7d7e5cf",
    "pad-merged": "03682c113786462043ca6b4f8fe995ff3eebe7c18503405c07359e975288d8ab",
    "phone-merged": "9e9170145d977da10aeb9412d5a9256690763d4d0a8250e542480a4380062416",
}


def stage(root, work):
    """Only copy and preprocess the pinned source files. Map headers into the include tree."""
    digest = hashlib.sha256()
    root = root.resolve(strict=True)
    paths = (HERE / "sources.txt").read_text().splitlines()
    require(paths == sorted(set(paths)), "MiCode 文件列表重复或顺序异常。")
    for name in paths:
        src = root / name
        require(
            not Path(name).is_absolute() and ".." not in Path(name).parts and src.resolve() == src,
            "来源路径异常。",
        )
        require(regular(src) and src.stat().st_size <= 2**20, "需要固定提交中的 " + name)
        data = src.read_bytes()
        digest.update((hashlib.sha256(data).hexdigest() + "  " + name + "\n").encode())
        dst = work / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
    require(digest.hexdigest() == INPUTS, "MiCode 输入内容偏离固定版本，停止编译。")

    # Recreate the two platform aliases and Linux's input header link without using symlinks.
    common = work / "common-gki/include"
    (common / "dt-bindings/input").mkdir()
    shutil.copyfile(
        common / "uapi/linux/input-event-codes.h", common / "dt-bindings/input/linux-event-codes.h"
    )
    vendor = work / "xring-modules/include/dt-bindings/xring"
    shutil.copytree(work / "platform/O3", vendor / "platform-specific")
    shutil.copytree(work / "platform/O3/common", vendor / "common")
    return len(paths)


def compile_tree(work, tools, name):
    env = os.environ.copy()
    if tools:
        env["PATH"] = str(tools.resolve() / "bin") + os.pathsep + env["PATH"]
        env["DYLD_LIBRARY_PATH"] = str(tools.resolve() / "lib")

    def run(*args, dt=False):
        result = subprocess.run(args, cwd=work, capture_output=True, timeout=90, env=env if dt else None)
        require(result.returncode == 0, args[0] + " 执行失败。请核对工具版本及依赖。")
        return result.stderr.decode(errors="replace")

    source = BOARDS[name]
    run(
        "clang",
        "-E",
        "-x",
        "assembler-with-cpp",
        "-nostdinc",
        "-undef",
        "-D__DTS__",
        "-Ixring-modules/include",
        "-Icommon-gki/include",
        DTS / source,
        "-o",
        name + ".dts",
    )
    log = run("dtc", "-@", "-I", "dts", "-O", "dtb", "-o", name + ".dtb", name + ".dts", dt=True)
    if name != "basic":
        run("fdtoverlay", "-i", "basic.dtb", "-o", name + "-merged.dtb", name + ".dtb", dt=True)
    key = "basic" if name == "basic" else name + "-merged"
    blob = (work / (key + ".dtb")).read_bytes()
    require(hashlib.sha256(blob).hexdigest() == TREES[key], "编译结果与样本不同。请复查 Clang 和 dtc 版本。")
    return key, blob, dict(Counter(re.findall(r"Warning \((\w+)\)", log)))
