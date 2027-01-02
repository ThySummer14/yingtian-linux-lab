"""Read-only prerequisites and an offline hash check for Ginhui/MilinOS.

Keep these inputs out of the APK installation catalog. The system and console
have separate releases. The expected stream digest also lives in the pinned APK.
"""

import hashlib

from .common import regular, require

GITHUB = "https://github.com/Ginhui/MilinOS/releases"
CONSOLE = "MilinConsole.apk"
SUPPORT = "support.tar.gz"
PARTS = ("rootfs.tar.gz.001", "rootfs.tar.gz.002")
FILES = {
    CONSOLE: (201522, "e899dca0f36d395c12ea49ab0ec20d16377fd061216434d480f9ae79717face2"),
    SUPPORT: (215662773, "05ef3d93dd5326aac449f4a8f453fee4a429a8a7ed8413946e0b4c03d6248219"),
    PARTS[0]: (1879048192, "6d81ee874c838382f446194adeb71e251d99b25068a756f3f3535277aa3e2016"),
    PARTS[1]: (1035850742, "488a1b87ebf9558cca4c6fce812b905685120800aebc8e5e8214255314300ade"),
}
ROOTFS = "114c40a69e7a2a56c66a56828ebacb88fc57bc2f1febbba8f2168ebf0468d68a"
TITLE = "米粒 MilinOS · 控制台 1.0.1 / 桌面 1.0"
LABELS = {"verified": "一致", "missing": "未找到", "invalid": "文件异常", "unknown": "无法读取"}
NOTE = (
    "KDE 桌面和应用沿用安卓内核。安装需要已有的 KernelSU 授权。"
    "此检查不申请权限，不安装或启动桌面。请分别验证触笔、GPU 加速、画面传递和实际帧率。"
)


def verify(folder):
    require(folder.is_dir() and not folder.is_symlink(), "请选择存放米粒四个原始文件的本机目录。")
    stream = hashlib.sha256()
    result = {}
    for name, (size, expected) in FILES.items():
        path = folder / name
        try:
            if not regular(path):
                result[name] = "invalid" if path.is_symlink() or path.exists() else "missing"
                continue
            if path.stat().st_size != size:
                result[name] = "invalid"
                continue
            sha = hashlib.sha256()
            with path.open("rb") as f:
                left = size
                while left:
                    block = f.read(min(left, 1024 * 1024))
                    if not block:
                        break
                    left -= len(block)
                    sha.update(block)
                    if name in PARTS:
                        stream.update(block)
                exact = not left and not f.read(1) and sha.hexdigest() == expected
            result[name] = "verified" if exact else "invalid"
        except OSError:
            result[name] = "unknown"
    joined = all(result[x] == "verified" for x in PARTS) and stream.hexdigest() == ROOTFS
    return {
        "release": TITLE,
        "files": result,
        "rootfs_stream": joined,
        "complete": joined and all(s == "verified" for s in result.values()),
        "notice": "仅核对固定版本的文件和分卷顺序，未解压或执行任何内容，未检查设备。",
    }


def inventory():
    return {
        "release": TITLE,
        "files": [
            {
                "name": name,
                "version": "v1.0.1" if name == CONSOLE else "v1.0",
                "bytes": size,
                "sha256": sha,
            }
            for name, (size, sha) in FILES.items()
        ],
        "rootfs_sha256": ROOTFS,
        "releases": GITHUB,
        "notice": NOTE,
    }


# Only fixed, public host prerequisites from the device-side check. No privilege escalation.
PROBES = {
    "mounts": " && ".join(
        f"[ -d {d} ] && [ -r {d} ]"
        for d in ("/system", "/system_ext", "/vendor", "/apex", "/linkerconfig", "/system/lib64")
    ),
    "gles": "[ -s /vendor/lib64/egl/libGLES_mali.so ] && [ -r /vendor/lib64/egl/libGLES_mali.so ]",
    "vulkan": "[ -s /vendor/lib64/hw/vulkan.mali.so ] && [ -r /vendor/lib64/hw/vulkan.mali.so ]",
    "linker": "[ -s /apex/com.android.runtime/bin/linker64 ] && [ -r /apex/com.android.runtime/bin/linker64 ]",
    "mali": "[ -c /dev/mali0 ]",
}
NAMES = {
    "mounts": "安卓系统目录",
    "gles": "Mali GLES 库",
    "vulkan": "Mali Vulkan 库",
    "linker": "64 位链接器",
    "mali": "Mali 设备节点",
}


def observe(target):
    cmd = "; ".join("if " + test + "; then echo yes; else echo unknown; fi" for test in PROBES.values())
    lines = target.query(cmd).splitlines()
    if len(lines) != len(PROBES) or not set(lines) <= {"yes", "unknown"}:
        return {}
    return dict(zip(PROBES, (True if line == "yes" else None for line in lines)))


def assess(info, hosts=None):
    checks = []
    wrong = info["emulator"] or info["device"] == "other" or info["maker"] == "other" or info["abi"] == "other"
    model = (info["maker"], info["device"], info["model"], info["abi"]) == (
        "Xiaomi",
        "yingtian",
        "M367FC",
        "arm64-v8a",
    )
    if wrong:
        checks.append(("stop", "当前记录不属于目标零售环境。"))
    elif not model:
        checks.append(("check", "未同时确认 Xiaomi、yingtian、M367FC 和 arm64-v8a。"))
    else:
        checks.append(("note", "机型和默认架构与米粒的设备样例相符。"))
    if info["owner"] is not True:
        checks.append(("stop", "请先回到安卓主用户再检查。"))
    if any(info[name] is not True for name in ("booted", "zygote", "surface", "input_service")):
        checks.append(("stop", "安卓启动、显示、应用或输入服务未完全确认。暂缓切换。"))
    free = info["free_kib"]
    if free is None:
        checks.append(("check", "需确认可用空间，安装指南要求至少 13 GB。"))
    elif free * 1024 < 13_000_000_000:
        checks.append(("stop", "可用空间低于安装指南要求的 13 GB。"))
    else:
        checks.append(("note", "可用空间达到 13 GB，另给画稿和软件留足余量。"))
    if info["api"] != 37:
        checks.append(("check", "参考环境为 Android 17，当前记录需重新核实。"))
    if not hosts:
        checks.append(("check", "尚未核对安卓目录、Mali 驱动、设备节点和 64 位链接器。"))
    else:
        missing = [NAMES[k] for k in PROBES if hosts.get(k) is not True]
        if missing:
            checks.append(
                ("check", "普通 ADB 无法确认以下项目，可能受访问限制" + " · " + "、".join(missing) + "。")
            )
        else:
            checks.append(("note", "普通 ADB 能看到指定驱动文件和节点。尚未加载驱动。"))
    return {
        "release": TITLE,
        "status": "stop" if any(x[0] == "stop" for x in checks) else "check",
        "host_files": hosts or {},
        "checks": [{"level": level, "body": message} for level, message in checks],
        "notice": NOTE,
    }


def describe(data):
    lines = [data["release"]]
    if "checks" in data:
        lines += [r["body"] for r in data["checks"]]
    elif "complete" in data:
        lines.extend(f"{k} · {LABELS[v]}" for k, v in data["files"].items())
        lines.append("分卷合并摘要一致。" if data["rootfs_stream"] else "未能确认完整的根文件系统。")
    else:
        lines.append(data["releases"])
        lines.extend(
            f"{f['name']} · {f['version']} · {f['bytes']:,} 字节\n  {f['sha256']}" for f in data["files"]
        )
        lines.append("根文件系统整体 SHA-256\n  " + data["rootfs_sha256"])
    return "\n".join([*lines, data["notice"]])
