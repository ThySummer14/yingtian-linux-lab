"""Chinese command line. Importing this module alone does not access any devices."""

import argparse
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from . import VERSION, assets, backup, device, diagnostics, install, plan
from .common import Problem, json_text, new_dir, publish, require


def parser():
    tool = "python3 yingtian.pyz" if sys.argv[0].endswith(".pyz") else "python3 -m deploy"
    p = argparse.ArgumentParser(
        prog=tool, allow_abbrev=False, description="小米平板 9 Pro Max 多系统部署助手 · 默认预演"
    )
    p.add_argument("--version", action="version", version=VERSION)
    sub = p.add_subparsers(dest="cmd", metavar="命令")

    def command(name, title, adb=False, cache=False, report=False):
        q = sub.add_parser(name, help=title, description=title, allow_abbrev=False)
        q.add_argument("--json", action="store_true", help="只输出 JSON")
        if adb:
            q.add_argument("--transport", type=int, metavar="ID", help="本次 adb devices -l 的 transport_id")
        if cache:
            q.add_argument(
                "--cache",
                type=Path,
                default=assets.DEFAULT_CACHE,
                help="本机安装包目录，默认 .work/deploy/cache",
            )
        if report:
            q.add_argument("--output", type=Path, help="在新目录中保存设备记录、计划和离线 HTML")
            q.add_argument("--before", type=Path, help="对比上次同设备的 device.json，需自行确认同一台平板")
        return q

    sub.add_parser("guide", help="交互式中文向导，适合第一次使用", allow_abbrev=False)
    command("doctor", "检查本机工具与文件，离线运行", cache=True)
    command("devices", "列出 ADB 临时连接编号，不显示序列号")
    demo = command("demo", "离线预演，所有设备输入均为示例", cache=True, report=True)
    demo.add_argument("--case", choices=plan.CASES, default="reference")
    command("scan", "只读检测平板，生成三条部署路线", adb=True, cache=True, report=True)
    review = command("review", "离线重新评估一份旧记录", cache=True, report=True)
    review.add_argument("record", type=Path, help="设备记录 device.json")
    prep = command("prepare", "核对版本锁定的发布包，仅 --fetch 联网", cache=True)
    prep.add_argument("target", choices=assets.GROUPS, nargs="?", default="all")
    prep.add_argument("--fetch", action="store_true", help="仅从锁定的 GitHub 发布页下载缺少的文件")
    for name, label in [
        ("stage-linux", "在电脑上准备 Linux 部署目录，不运行上游脚本"),
        ("check-stage", "根据原始发布包重新核对 Linux 部署目录"),
    ]:
        stage = command(name, label, cache=True)
        stage.add_argument("--dest", type=Path, required=True)
    from .kit import KINDS, POOL

    kit = command("make-kit", "只用本机已有文件生成便携目录，默认不含第三方软件", cache=True)
    kit.add_argument("--dest", type=Path, required=True)
    kit.add_argument(
        "--contents", choices=KINDS, default="tool", help="tool 仅工具，apps 加三份发布包，full 再加 Linux 缓存"
    )
    kit.add_argument("--pool", type=Path, default=POOL, help="linux-cache 的本机缓存目录")
    check = command("check-kit", "按工具内置的清单核对便携目录")
    check.add_argument("folder", type=Path)
    bulk = command("linux-cache", "可选，大约 2.52 GB。检查并可预取本次 Linux 依赖快照。")
    bulk.add_argument("--dest", type=Path, default=POOL)
    bulk.add_argument("--section", choices=("all", "base", "packages", "metadata"), default="all")
    bulk.add_argument("--fetch", action="store_true", help="下载缺少的锁定文件。不会运行安装脚本。")
    bulk.add_argument(
        "--from-dir", type=Path, action="append", default=[], help="按文件名和摘要复用指定目录，可重复"
    )
    deps = command("linux-deps", "在 Arch Linux 或离线数据库内比较软件名称与锁定版本")
    deps.add_argument(
        "--database", type=Path, help="可选，用离线 pacman 数据库目录查询，例如挂载镜像的 var/lib/pacman"
    )
    put = command("install", "首次安装锁定的安卓 APK，不安装系统本体", adb=True, cache=True)
    put.add_argument("package", choices=("idroid", "switcher"))
    put.add_argument("--apply", action="store_true", help="在当前设备上首次安装指定应用，默认只预演")
    for q in (prep, put):
        q.add_argument("--apksigner", type=Path, help="用已安装的 Android SDK apksigner 额外核对 APK 签名")
    save = command("backup", "备份一个已导出的文件夹，不读取应用私有数据", adb=True)
    group = save.add_mutually_exclusive_group(required=True)
    group.add_argument("--local", type=Path, help="电脑或 Linux 上的导出目录")
    group.add_argument("--device", help="安卓共享目录，例如 Documents/画稿导出")
    save.add_argument("--dest", required=True, type=Path, help="本机新目录")
    verify = command("verify", "逐文件复核备份完整性")
    verify.add_argument("folder", type=Path)
    restore = command("restore", "先验证备份，仅恢复至新目录", adb=True)
    restore.add_argument("folder", type=Path)
    target = restore.add_mutually_exclusive_group(required=True)
    target.add_argument("--dest", type=Path, help="恢复至本机新目录")
    target.add_argument("--to-device", action="store_true", help="安卓 Documents 内新建目录，默认预演")
    restore.add_argument("--apply", action="store_true", help="仅配合 --to-device，确认写入新目录")
    from .inspection import CASES

    gpu = command("gpu-check", "按设备检查 iDroid 的 Vulkan 要求，支持离线交叉核对", adb=True)
    source = gpu.add_mutually_exclusive_group(required=True)
    source.add_argument("--device", action="store_true", help="只读已授权的 yingtian 平板")
    source.add_argument("--vkjson", type=Path, help="本地 Android Vulkan JSON，不会保存原文")
    source.add_argument("--scan", type=Path, help="已有 device.json，仅含两项能力读数")
    source.add_argument("--example", action="store_true", help="公开 O3 样本 #5241，无需设备")
    gpu.add_argument("--probe", type=Path, help="可选，配合同次采集的 --vkjson 使用的独立探针 NDJSON")
    symptom = command("display", "按画面症状查看复测方法，离线运行")
    symptom.add_argument(
        "case", choices=CASES, help="windows 窗口黑条，snapshot 静止消失，icons 图标缺失，delivery 停帧"
    )
    verify_milin = command("milin", "列出固定版本，或仅核对本机米粒发布文件")
    verify_milin.add_argument("--folder", type=Path, help="控制台 APK、support.tar.gz 和两个系统分卷的目录")
    check_return = command("return-check", "只读检查返回安卓后的亮屏、输入、用户和网络", adb=True)
    check_return.add_argument("--samples", type=int, default=3, choices=range(2, 11), help="间隔 1 秒")
    check_return.add_argument("--require-network", action="store_true", help="要求每次均通过安卓网络验证")
    check_return.add_argument("--export", help="安卓共享目录中已导出的作品，需配合 --backup")
    check_return.add_argument("--backup", type=Path, help="已验证的本地备份目录")
    samples = command("samples", "在新目录生成画面、触笔、Krita 分层图及 Blender 模型样例")
    samples.add_argument("--dest", type=Path, required=True, help="新的样例目录")
    diagnosis = command("idroid-log", "离线检查 iDroid 导出 ZIP 里的图形诊断")
    diagnosis.add_argument("archive", type=Path)
    diagnosis.add_argument("--compare", type=Path, help="另一份独立导出的 ZIP，仅比较当前交付日志")
    abi = command("linux-libs", "离线核对 Android Venus 客户端需要的显示库版本")
    abi.add_argument("--lib-dir", type=Path, help="指向已解开的 usr/lib，Linux 上默认 /usr/lib")
    traces = command("linux-buffers", "统计单个应用的本地 Wayland 客户端日志，原始文件可能含私密信息，请勿分享")
    traces.add_argument("log", type=Path, help="本机 WAYLAND_DEBUG=client 日志文件")
    command("linux-session", "在 Linux 桌面分别识别 Wayland、EGL、GLX 和 Vulkan，不测帧率")
    command("linux-graphics", "在普通 Linux 会话内枚举 Vulkan 并绘制三帧 GLES 测试图")
    linux = command("linux-check", "在运行中的 Linux 里只读采样。输出 JSON。")
    linux.add_argument("--pair", action="store_true", help="同一终端手动操作前、后各采一次")
    linux.add_argument("--save", type=Path, help="另存为新的采样文件")
    audit = command("linux-review", "离线重算一次合盖或退出游戏前后的变化")
    audit.add_argument("record", type=Path)
    return p


def run(args):
    cmd = args.cmd
    if cmd == "doctor":
        try:
            has_adb = bool(device.adb_binary())
        except Problem:
            has_adb = False
        return {
            "version": VERSION,
            "python": ".".join(map(str, sys.version_info[:3])),
            "adb": has_adb,
            "apksigner_on_path": bool(shutil.which("apksigner")),
            "cache": assets.status(args.cache),
        }
    if cmd == "devices":
        states = {"device": "在线", "unauthorized": "未授权", "offline": "离线"}
        return {
            "devices": [
                {"transport": k, "state": states.get(v[1], "其他模式")}
                for k, v in device.Bridge().devices().items()
            ]
        }
    if cmd in ("demo", "scan", "review"):
        from .report import render

        extra = None
        if cmd == "demo":
            snapshot = plan.record(plan.example(args.case), args.case)
        elif cmd == "scan":
            info, extra = device.Bridge().connect(args.transport).scan(extended=True)
            snapshot = plan.record(info, "adb")
        else:
            snapshot = plan.read_record(args.record)
        old = plan.read_record(args.before) if args.before else None
        data = plan.build(snapshot, assets.status(args.cache), old, cmd == "review", extra=extra)
        if args.output:
            html = render(data)
            new_dir(args.output)
            publish(args.output / "device.json", json_text(snapshot))
            publish(args.output / "plan.json", json_text(data))
            publish(args.output / "index.html", html)
        return data
    if cmd in ("gpu-check", "display"):
        from . import inspection

        return inspection.command(args) if cmd == "gpu-check" else inspection.symptom(args.case)
    if cmd == "milin":
        from . import milin

        return milin.verify(args.folder) if args.folder else milin.inventory()
    if cmd == "return-check":
        from continuity import android

        require((args.export is None) == (args.backup is None), "请同时提供 --export 和 --backup。")
        return android.assess(
            device.Bridge().connect(args.transport),
            samples=args.samples,
            need_network=args.require_network,
            folder=args.export,
            reference=args.backup,
        )
    if cmd == "prepare":
        return assets.prepare(args.cache, args.target, args.fetch, args.apksigner)
    if cmd == "stage-linux":
        return assets.stage_linux(args.cache, args.dest)
    if cmd == "check-stage":
        return assets.check_stage(args.cache, args.dest)
    if cmd in ("make-kit", "check-kit"):
        from . import kit

        if cmd == "make-kit":
            return kit.make(args.dest, args.contents, args.cache, args.pool)
        return kit.verify(args.folder)
    if cmd in ("linux-cache", "linux-deps"):
        from . import bundle

        if cmd == "linux-deps":
            return bundle.installed(args.database)
        return bundle.audit(args.dest, args.section, args.fetch, args.from_dir, args.fetch and not args.json)
    if cmd == "install":
        return install.install(
            device.Bridge().connect(args.transport), args.cache, args.package, args.apply, args.apksigner
        )
    if cmd == "backup":
        if args.local:
            return backup.backup_local(args.local, args.dest)
        backup.safe_folder(args.device)
        return backup.backup_device(device.Bridge().connect(args.transport), args.device, args.dest)
    if cmd == "verify":
        return backup.stats(backup.check_backup(args.folder)[1])
    if cmd == "restore":
        if args.to_device:
            return backup.restore_device(device.Bridge().connect(args.transport), args.folder, args.apply)
        require(not args.apply, "--apply 仅配合 --to-device。")
        return backup.restore_local(args.folder, args.dest)
    if cmd == "samples":
        from . import samples

        return samples.generate(args.dest)
    if cmd == "idroid-log":
        return diagnostics.idroid_zip(args.archive, args.compare)
    if cmd == "linux-libs":
        from . import linkage

        require(args.lib_dir is not None or sys.platform == "linux", "请指定 --lib-dir 或在 Linux 内运行。")
        return linkage.scan(args.lib_dir or Path("/usr/lib"))
    if cmd == "linux-buffers":
        from . import wayland_trace

        return wayland_trace.inspect(args.log)
    if cmd == "linux-session":
        from . import session_gpu

        return session_gpu.observe()
    if cmd == "linux-graphics":
        from .graphics import graphics

        return graphics()
    if cmd == "linux-check":
        result = diagnostics.linux_check(args.pair)
        if args.save:
            publish(args.save, json_text(result))
        return result
    if cmd == "linux-review":
        return diagnostics.review_linux(args.record)
    raise Problem("未知操作。")


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if not args.cmd:
        p.print_help()
        print(f"\n不用设备即可试用\n  {p.prog} demo --output .work/preview")
        return 0
    try:
        if args.cmd == "guide":
            from . import guide

            return guide.menu(p, run)
        result = run(args)
        if args.json or args.cmd == "linux-check":
            print(json_text(result), end="")
        else:
            from .report import describe

            print(describe(args, result))
        if args.cmd == "return-check" and not result["ready"]:
            return 3
        if args.cmd == "milin" and args.folder and not result["complete"]:
            return 3
        if args.cmd == "linux-cache" and not result["complete"]:
            return 3
        if args.cmd == "linux-libs" and result["state"] not in ("matched", "not-needed"):
            return 3
        if args.cmd == "linux-graphics" and result["gles"]["state"] != "verified":
            return 3
        return 0
    except (Problem, OSError, subprocess.SubprocessError, ValueError, zipfile.BadZipFile, EOFError) as e:
        message = (
            str(e)
            if isinstance(e, Problem)
            else "操作未完成。请检查目标路径、可用空间、工具和连接，保留原件后重试。"
        )
        if getattr(args, "json", False):
            print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
        else:
            print("未完成 · " + message, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("操作已中断。请保留原件，重新核对设备状态和未完成的目录。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
