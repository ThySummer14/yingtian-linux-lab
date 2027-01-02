"""Interactive frontend. Uses the same device checks and write paths as the CLI."""

import secrets
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from . import VERSION, assets, backup, device, install, report
from .common import Problem, require

MENU = """
  1   预览三条路线（示例数据）      2   扫描已连接的平板
  3   检查安装包，可选下载           4   生成 Linux 部署目录
  5   备份安卓导出的作品             6   验证备份并在电脑试恢复
  7   预演首次安装安卓应用           8   核对 Linux 依赖缓存
  9   对比切换前后两次扫描          10   查看玄戒 GPU 公开样本
 11   分析 iDroid 诊断包            12   检查返回安卓后的状态
 13   核对米粒桌面文件              14   排查苹果系统画面
 15   比较两份 iDroid 画面日志       16   在 Linux 内检查当前桌面
 17   检查单个 Linux 应用的画面提交   18   生成画面、画稿和建模样例
  0   退出
"""


def new_path(label):
    suffix = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
    return Path("Yingtian") / (label + "-" + suffix)


def choose(label):
    root = Path("Yingtian")
    candidates = sorted((d for d in root.glob(label + "-*") if d.is_dir() and not d.is_symlink()), reverse=True)
    require(candidates, "请先通过菜单生成" + label + "。")
    for i, path in enumerate(candidates, 1):
        print(i, repr(path.name))
    number = input("选择编号，留空取消 > ").strip()
    if not number:
        return None
    require(number in {str(i) for i in range(1, len(candidates) + 1)}, "没有这个编号。")
    return candidates[int(number) - 1]


def ask_install():
    print("1  iDroid（iPadOS 与 macOS 共用）    2  OmarchySwitch（Linux 切换器）")
    key = {"1": "idroid", "2": "switcher"}.get(input("选择应用，其他键取消 > ").strip())
    if not key:
        return
    target = device.Bridge().connect()
    cache = assets.DEFAULT_CACHE
    result = install.install(target, cache, key)
    if result["state"] == "already-installed":
        print("设备上已有相同应用，跳过。")
        return
    print("仅预演 ·", assets.CATALOG[key]["name"], "· 连接编号", target.number)
    print("继续会在安卓主用户下首次安装上面这个 APK，不会启动应用、获取 root 或安装系统。")
    if input("输入「安装 " + key + "」继续，其他输入取消 > ").strip() != "安装 " + key:
        print("已取消。")
        return
    target.same()
    result = install.install(target, cache, key, True)
    print("安装后已核对设备上的 APK。" if result["state"] == "verified" else "已有相同文件，跳过。")


def menu(parser, run):
    require(sys.stdin.isatty() and sys.stdout.isatty(), "请在交互式终端中打开向导，或使用 demo 离线预览。")

    def execute(*args):
        options = parser.parse_args([str(x) for x in args])
        result = run(options)
        print(report.describe(options, result))
        return result

    print("\nYINGTIAN   /   小米平板 9 Pro Max   /   v" + VERSION)
    print("尚无零售实机验证。这里不会解锁、刷分区或运行 Linux 安装脚本。")
    print("第一次建议选 1。连接平板时仅保留一台已经授权的设备。")
    while True:
        try:
            print(MENU)
            cmd = input("选择编号 > ").strip()
            if cmd == "0":
                return 0
            if cmd in ("1", "2", "9"):
                dest = new_path("示例" if cmd == "1" else "扫描")
                args = ["demo" if cmd == "1" else "scan", "--output", dest]
                if cmd == "9":
                    print("请确认两次使用同一台设备。扫描记录不保存序列号。")
                    old = choose("扫描")
                    if old is None:
                        continue
                    args.extend(["--before", old / "device.json"])
                execute(*args)
                if sys.platform == "darwin" and input("在浏览器中查看本地报告？输入 1 打开 > ").strip() == "1":
                    subprocess.run(
                        ["/usr/bin/open", str((dest / "index.html").resolve())], check=True, timeout=15
                    )
            elif cmd == "3":
                data = execute("doctor")
                if "invalid" in data["cache"].values():
                    print("检测到文件异常，请保留原件并在新目录内重新准备。")
                elif "missing" in data["cache"].values():
                    print("下载来源为 GitHub 的 tiann/iDroid 和 BoomJY，三份完整文件共约 70 MB。")
                    if input("输入「下载」获取缺少的文件，其他输入返回 > ").strip() == "下载":
                        execute("prepare", "all", "--fetch")
            elif cmd == "4":
                dest = new_path("Omarchy")
                execute("stage-linux", "--dest", dest)
                print("已生成", dest)
            elif cmd == "5":
                print("请先在绘画应用里导出作品。备份是明文，只复制指定目录里的普通文件。")
                path = input("安卓共享目录，如 Documents/画稿导出，留空返回 > ").strip()
                if path:
                    backup.safe_folder(path)
                    dest = new_path("备份")
                    execute("backup", "--device", path, "--dest", dest)
                    print("已生成", dest, "，可用 6 验证和试恢复。")
            elif cmd == "6":
                folder = choose("备份")
                if folder is not None:
                    execute("verify", folder)
                    dest = new_path("试恢复")
                    execute("restore", folder, "--dest", dest)
                    print("请实际打开这里的作品确认内容完整。", dest)
            elif cmd == "7":
                ask_install()
            elif cmd == "8":
                execute("linux-cache")
            elif cmd == "10":
                execute("gpu-check", "--example")
            elif cmd == "11":
                path = input("导出的 iDroid 诊断 ZIP 路径，留空返回 > ").strip()
                if path:
                    execute("idroid-log", path)
            elif cmd == "15":
                first = input("第一份诊断 ZIP 路径，留空返回 > ").strip()
                if first:
                    other = input("第二份诊断 ZIP 路径，留空返回 > ").strip()
                    if other:
                        execute("idroid-log", first, "--compare", other)
            elif cmd == "16":
                execute("linux-session")
            elif cmd == "18":
                dest = new_path("实测样例")
                execute("samples", "--dest", dest)
                print("样例目录", dest)
            elif cmd == "17":
                trace = input(
                    "本机的 Wayland 客户端日志可能包含输入内容，请勿分享原文。输入路径，留空返回 > "
                ).strip()
                if trace:
                    execute("linux-buffers", trace)
            elif cmd == "12":
                print("请回到安卓主用户并解锁。这里只读检查系统状态，不含对画稿内容的检查。")
                execute("return-check")
            elif cmd == "13":
                folder = input("米粒原始文件所在目录，留空查看清单 > ").strip()
                if folder:
                    execute("milin", "--folder", folder)
                else:
                    execute("milin")
            elif cmd == "14":
                from .inspection import CASES

                options = list(CASES)
                for n, key in enumerate(options, 1):
                    print(n, CASES[key][0])
                choice = input("选择症状，留空返回 > ").strip()
                if choice in {str(n) for n in range(1, len(options) + 1)}:
                    execute("display", options[int(choice) - 1])
            else:
                print("请选择菜单中的编号。")
        except EOFError:
            return 0
        except Problem as exc:
            print("未完成 ·", exc)
        except (OSError, subprocess.SubprocessError, ValueError):
            print("未完成，请检查设备连接与本机文件，保留原件后重试。")
