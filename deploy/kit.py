"""Local, relocatable kits. Only the explicit pinned files are copied."""

import hashlib
import os
import shutil
from pathlib import Path

from . import VERSION, assets, bundle, pack, plan, report
from .common import file_sha, json_text, new_dir, publish, read_json, require

KINDS = {
    "tool": "仅工具与示例",
    "apps": "工具、示例与三份上游文件",
    "full": "工具、示例、三份上游文件与 Linux 缓存",
}
POOL = Path(".work/deploy/linux-cache")
START = "启动.command"
ENTRY = b'#!/bin/sh\nset -eu\ncd "$(dirname "$0")"\nexec python3 -IB ./yingtian.pyz guide\n'


def content(kind):
    require(isinstance(kind, str) and kind in KINDS, "离线包类型不支持。")
    state = {k: ("missing" if kind == "tool" else "verified") for k in assets.CATALOG}
    data = plan.build(plan.record(plan.example("reference"), "reference"), state)
    preview = report.render(data, portable=True)
    readme = f"""Yingtian {VERSION}  /  小米平板 9 Pro Max 多系统部署助手
{KINDS[kind]}。仅在模拟器验证。预览页使用示例数据，不表示已连接设备。

先打开「预览.html」，不联网也能看三条路线。Mac 上双击「启动.command」进入向导。
也可以在本目录的终端中运行以下命令（需要 Python 3.9 或更新版本）。

  python3 yingtian.pyz guide
  python3 yingtian.pyz doctor
  python3 yingtian.pyz check-kit .
  python3 yingtian.pyz gpu-check --example
  python3 yingtian.pyz milin
  python3 yingtian.pyz samples --dest Yingtian-Demo

菜单 18 可生成触笔测试页、分层画稿和三维模型。建议先用样例试画，保持原稿不动。

拿到四份米粒原始文件后可用 milin --folder Milin 核对。所有离线包都不含这四份文件。
进入 Linux 后可在普通账号下用 linux-session 查看当前桌面，再用 linux-graphics 检验离屏绘制。

拿到平板后，准备 Android SDK Platform-Tools 和已授权的 ADB 连接。
先扫描平板，导出重要作品并试恢复。确认无误后再决定是否首次安装普通应用。
向导中的报告、备份与 Linux 部署目录在本目录下的 Yingtian 文件夹内。
备份是明文，只包含自行导出的文件。不要把使用过的目录或任何安装包公开分享。

Omarchy 与米粒 KDE 都使用安卓内核，需要已有的 root 授权和不同的启动环境。依赖缓存用于复现实验，上游脚本不会自动使用它。
macOS 和 iPadOS 共用 iDroid。工具不含 Apple 系统文件，不负责安装或启动这两套系统。
工具不解锁、不提权、不写系统分区，也不执行第三方安装脚本。
复核工具来源时，请从可信副本检查。目录里的清单不能证明它自己的来源。

文档与源代码
https://github.com/ThySummer14/yingtian-linux-lab/tree/main/deploy
"""
    return {
        "yingtian.pyz": pack.build(),
        START: ENTRY,
        "使用说明.txt": readme.encode(),
        "预览.html": preview.encode(),
    }


def index(kind, local):
    rows = {n: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} for n, data in local.items()}
    if kind != "tool":
        for item in assets.CATALOG.values():
            rows[(assets.DEFAULT_CACHE / item["name"]).as_posix()] = {
                "bytes": item["size"],
                "sha256": item["sha256"],
            }
    if kind == "full":
        for name, (size, sha, _) in bundle.inventory("all").items():
            rows[(POOL / name).as_posix()] = {"bytes": size, "sha256": sha}
    return {"version": VERSION, "contents": kind, "files": rows}


def verify(dest):
    require(dest.is_dir() and not dest.is_symlink(), "没有找到离线包目录。")
    path = dest / "manifest.json"
    manifest = read_json(path)
    require(isinstance(manifest, dict), "清单格式异常。")
    kind = manifest.get("contents")
    expected = index(kind, content(kind))
    require(path.read_bytes() == json_text(expected).encode(), "清单有变化或版本不同，请使用同版本核对。")
    for name, row in expected["files"].items():
        relative = Path(name)
        path = dest / relative
        require(
            all(not (dest / p).is_symlink() for p in relative.parents)
            and bundle.matches(path, row["bytes"], row["sha256"]),
            "文件缺失、路径异常或内容不一致 · " + name,
        )
    return {
        "contents": kind,
        "files": len(expected["files"]),
        "bytes": sum(r["bytes"] for r in expected["files"].values()),
        "verified": True,
        "sha256": file_sha(dest / "yingtian.pyz"),
    }


def make(dest, kind, cache, pool):
    local = content(kind)
    manifest = index(kind, local)
    if kind != "tool":
        assets.prepare(cache, "all")
    if kind == "full":
        require(bundle.audit(pool)["complete"], "请先通过 linux-cache 核对全部依赖。")
    new_dir(dest)
    require(
        shutil.disk_usage(dest).free >= sum(r["bytes"] for r in manifest["files"].values()), "可用空间不足。"
    )
    for name, data in local.items():
        if name == START:
            with os.fdopen(os.open(dest / START, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o700), "wb") as f:
                f.write(data)
        else:
            publish(dest / name, data)
    if kind != "tool":
        for key, item in assets.CATALOG.items():
            publish(dest / assets.DEFAULT_CACHE / item["name"], assets.read(cache, key))
    if kind == "full":
        require(bundle.audit(dest / POOL, sources=[pool])["complete"], "依赖复制失败，请保留原件。")
    publish(dest / "manifest.json", json_text(manifest))
    return verify(dest)
