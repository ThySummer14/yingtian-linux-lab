"""Offline overview. No live device, VM, download or deployment actions."""

import argparse
import sys
from pathlib import Path

from deploy import plan
from deploy.common import Problem, read_json, require

from . import android, baselines, desktop, desktop_recovery, eligibility, vulkan
from .features import avd_lab
from .graphics import checks as graphics
from .port import sources
from .reims import checks as reims
from .route import replay as route

HERE = Path(__file__).resolve().parent


def verify_return(report):
    wanted = {
        "before": "matched",
        "wake": "matched",
        "reboot": "matched",
        "sleep": "skipped",
        "one_byte_difference": "different",
    }
    cases = report["cases"]
    require(
        report["isolated_avd"] is True
        and report["services_passed_asleep"] is True
        and report["old_transport_rejected_after_reboot"] is True
        and cases.keys() == wanted.keys(),
        "安卓实验记录不完整。",
    )
    for name, files in wanted.items():
        case = cases[name]
        require(
            case == android.evaluate(case["samples"], case["network_required"], files)
            and case["ready"] is (files == "matched"),
            "返回安卓的预期结果不同。",
        )


def verify_policies(routes, heaps):
    require(
        routes["cases"] == list(route.CASES)
        and routes["overrides"] == route.OVERRIDES
        and routes["results"].keys() == route.PINS.keys(),
        "显示选项样本不完整。",
    )
    for name, (_, commit, *_) in route.PINS.items():
        prefer = name in ("pr6338", "tablet")
        require(
            routes["results"][name]
            == {
                "commit": commit,
                "checks": len(route.CASES) * len(route.OVERRIDES),
                "reader_defaults": ["mac", "codename", "model"] if prefer else [],
            },
            "显示选项与固定版本不匹配。",
        )
    release = heaps["variants"][reims.APK["tag"]]
    patch = heaps["variants"]["pr5409"]
    require(
        heaps["official"] == route.PINS["release"][1] == reims.HEADERS["archives"]["idroid.tar.gz"]["commit"]
        and heaps["pr5409"] == "fe8aa808880ce4274829775bb6dc4c1706758d42"
        and len(patch["upstream_rust_tests_passed"]) == 7
        and release["runtime_extract_sha256"] == heaps["variants"]["parent"]["runtime_extract_sha256"]
        and patch["guest"]["refused"] == [False, False, 1]
        and patch["guest"]["no_reply"] == [False, True, 2],
        "纹理分配或重试记录不完整。",
    )
    for case in ("dedicated", "disjoint"):
        require(
            release["host"][case][:3] == ["unsupported", "unsupported", "skipped"]
            and patch["host"][case][:3] == ["unsupported", "4096/256", "HeapOwn"],
            "缺少专用纹理的分配路径对照。",
        )


def saved():
    folder = HERE / "evidence"
    for track in desktop.TRACKS:
        desktop.verify(read_json(folder / f"desktop-{track}.json"), track)
        desktop_recovery.verify(read_json(folder / f"desktop-recovery-{track}.json"), track)
    verify_return(read_json(folder / "android-return.json"))
    port = read_json(HERE / "port/results.json")
    require(
        port["environment"] == "synthetic-host-only"
        and port["commits"] == [sources.COMMON, sources.GSI, sources.MODEM, sources.MICODE]
        and port["interfaces"]["host_page_bytes_from_source"] == 4096
        and port["corrupt_scan_rejected"] is True,
        "HXNU 版本或画面检查不符。",
    )
    graphics.verify(read_json(folder / "graphics.json"))
    reims.verify(read_json(folder / "reims.json"))
    avd_lab.verify(read_json(avd_lab.SAVED))
    heaps = read_json(HERE / "heap/evidence.json")
    verify_policies(read_json(HERE / "route/result.json"), heaps)
    baselines.check(heaps)
    print("已离线核对实验记录。未连接平板或启动虚拟机。")
    print("独立启动 · QEMU 中自编内核和小米更新包内核都能从只读盘进 Arch。未验证真机启动。")
    print("设备树 · 原版 UniXNU-XRING 探针返回后，恢复虚拟机设备树再进 Linux。未启动 XNU。")
    print("Linux · 两组桌面能在唤醒后继续编辑。图形服务退出时，tmux 保住了编辑进程。")
    print("安卓 · 熄屏和导出文件被改动时，返回检查都没有通过。")
    print("图形 · 6 组环境能单独回放 Vulkan。原版 gpud 仍在首次绘图前停止。")
    print("Reims · 实验连接在 4 组环境完成整屏读回，另外 2 组因图形功能不足被拒绝。")
    print("iDroid · 官方版显示路径默认为自动。平板优先用 Reader 和纹理分配改动分属两份提案。")
    print("合成 · 自写 Metal 图案经两条 Android 缓冲区路径交付，核对了 64 帧及保留的上一帧。")
    print("安卓窗口 · 独立检查了 78 个状态，包括单像素故障、保留前景和重建窗口。")
    print("窗口交付 · 3.4K 横竖屏分别通过。清空图层时，额外监听已提交的对照组未收到回收通知。")
    print("跨进程 · 40 组窗口内容与同进程对照一致。重复第一帧的旧通知没有提前释放第二帧。")
    print("尺寸 · 18 组模拟面板中，v0.15.2 的 10 组尺寸不一致。合并 #6278 后均一致。")
    print("显存 · 复用了模拟的临时图像内存。两版的一项原地读取测试都在回读前停止。")
    print("时序 · 单独移动光标可使画面编号跳号，不能据此计算丢帧。")
    print("米粒 · 软件渲染下两版 Blender 的四种预览组合通过。Portal 与米粒的缓冲区清单格式有别。")
    print("Portal · GNOME 窗口宽高互换时，7 个模拟笔点中有 1 个越界。候选修正后全部在画布内。")
    print("没有启动 Apple 系统。实机的笔、画面、休眠与切换仍待检验。")


def review(record):
    info = record["device"]
    result = eligibility.review(record)
    print(result["source"] + result["scope"])
    if info["emulator"] or info["maker"] != "Xiaomi" or info["device"] != "yingtian":
        print("缺少对应零售平板的记录。暂停设备判断。")
        return
    print("安卓 · 请先导出画稿，在另一处核对备份并用原应用重新打开。")
    if info["locked"] is False:
        print("BL · 记录显示未锁定。仍需核实自制镜像能否启动和如何恢复原厂系统。")
    elif info["locked"] is True:
        print("BL · 记录显示已锁定。试用 iDroid 应用无需解锁。")
    else:
        print("BL · 记录无法确认启动锁状态，先核实设备读数。")
    print("启动锁状态无法证明已有 root、独立 Linux 或可刷入的原生 macOS。")
    print("Linux · BoomJY 的锁定方案需要已有的临时 root，合盖和唤醒仍需验证。")
    print("iDroid ·", plan.graphics(info)["body"])
    for n, gpu in enumerate(info["gpu"], 1):
        checks = vulkan.classify(gpu)
        if checks["below"]:
            print(f"图形设备 {n} 低于常规要求的项目有", "、".join(checks["below"]))
        print(f"图形设备 {n} 仅有 {len(checks['observed'])} 项可确认符合。其余请用完整 vkjson 复核。")
    print("HXNU ·", result["release"], result["fixed_source"])
    for line in result["unmet"]:
        print("明确不满足 ·", line)
    for line in result["confirm"]:
        print("仍需核实 ·", line)
    print(result["notice"])


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线核对实验记录，或读取一份已有扫描。")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--scan", type=Path, help="部署助手保存的 device.json")
    inputs.add_argument("--demo", nargs="?", const="reference", choices=plan.CASES, help="演示记录")
    args = parser.parse_args(argv)
    if args.demo:
        review(plan.record(plan.example(args.demo), args.demo))
    elif args.scan:
        review(plan.read_record(args.scan))
    else:
        saved()


if __name__ == "__main__":
    try:
        main()
    except (Problem, AssertionError, OSError, ValueError, KeyError, TypeError):
        sys.exit("核对失败。请检查实验文件、版本和输入格式。")
