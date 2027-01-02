"""Compare cold virtual boots and full-frame verification on the same private disks."""

import argparse
import os
import platform
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path

from deploy.common import Problem, file_sha, json_text, publish, read_json, require
from . import __main__ as boot
from . import disk, machine, screen

SAVED = disk.HERE / "benchmark.json"
CASE = next(c for c in machine.CASES if c.name == "read-4k-panel")
QUERY = "a4d9e414800af545be7adf4baa1c2d6866c9ad9aa21e965e98de14e00d8bd318"
MODES = {"menu-query": (True, True), "auto-query": (False, True), "auto-fixed": (False, False)}
EVENTS = (
    "EFI entry",
    "EFI same volume",
    "PID 1 EFI QEMU virt",
    "ext4 read only",
    "systemd Arch Linux ARM",
    "seat ready",
    "terminal open",
    "frame0",
    "keyboard n",
    "frame1",
    "clean exit",
    "exit",
)
WORKERS = (0, 1, 2, 4, 6, 8, 12)  # Zero uses the calling thread and no executor.


def balanced(items, blocks):
    """Rotate an alternating low/high sequence and its reverse, balancing every adjacent pair."""
    n = len(items)
    order = [(-i // 2 if i % 2 else i // 2) for i in range(n)]
    for _ in range(blocks):
        for offset in range(n):
            row = tuple(items[(k + offset) % n] for k in order)
            yield row
            yield row[::-1]


def boots():
    return [mode for row in balanced(tuple(MODES), 4) for mode in row]


def checks():
    return [(i, order) for order in balanced(WORKERS, 3) for i in (0, 1)]


def setup():
    return {
        "case": CASE.name,
        "scope": "QEMU 11.2.0 HVF, 2 vCPU, 768 MiB, host page cache not flushed",
        "query_efi": QUERY,
        "efi": disk.APP,
        "kernel": disk.stub.PINS[CASE.page]["Image"],
        "frame_hashes": screen.frames(CASE),
        "menu_query_flags": {key: list(flags) for key, flags in MODES.items()},
        "workers": list(WORKERS),
        "event_ns_after_start": list(EVENTS),
        "sources": {
            name: file_sha(disk.HERE / name)
            for name in (
                "bench.py",
                "machine.py",
                "screen.py",
                "disk.py",
                "loader.c",
                "init",
                "prepare",
                "session",
                "client",
                "lab.service",
            )
        },
    }


def verify(data):
    require(isinstance(data, dict) and set(data) == {"setup", "host", "boots", "hash_ns"}, "基准记录缺项。")
    require(json_text(data["setup"]) == json_text(setup()), "测量程序、输入或条件不同。")
    host = data["host"]
    require(
        isinstance(host, dict)
        and set(host) == {"cpu", "memory_bytes", "cores", "python"}
        and all(isinstance(host[k], str) and host[k] for k in ("cpu", "python"))
        and all(type(host[k]) is int and host[k] > 0 for k in ("memory_bytes", "cores")),
        "主机条件不完整。",
    )
    rows, timings = data["boots"], data["hash_ns"]
    require(isinstance(rows, list) and len(rows) == len(boots()), "缺少启动样本。")
    for row, mode in zip(rows, boots()):
        require(
            isinstance(row, list)
            and len(row) == len(EVENTS) + 1
            and row[0] == mode
            and all(type(ns) is int and ns > 0 for ns in row[1:])
            and all(a < b for a, b in zip(row[1:], row[2:])),
            "启动顺序或时钟无效。",
        )
    require(isinstance(timings, list) and len(timings) == len(checks()), "缺少画面样本。")
    for row in timings:
        require(
            isinstance(row, list)
            and len(row) == len(WORKERS)
            and all(type(ns) is int and ns > 0 for ns in row),
            "画面计时无效。",
        )


def raster(work, frames):
    paths = [work / f"screen-{i}.ppm" for i in (0, 1)]
    with ExitStack() as stack:
        pools = {n: stack.enter_context(ThreadPoolExecutor(n)) if n else None for n in WORKERS}

        def sample(i, n):
            start = time.perf_counter_ns()
            digest = screen.raster(paths[i], CASE.width, CASE.height, i, pools[n])
            elapsed = time.perf_counter_ns() - start
            require(digest == frames[i]["rgb16"], "整帧核对不一致。")
            return elapsed

        for n in WORKERS:
            sample(0, n)
            sample(1, n)
        rows = []
        for index, order in checks():
            times = {n: sample(index, n) for n in order}
            rows.append([times[n] for n in WORKERS])
        return rows


def measure(args):
    brand, ram, cores = subprocess.check_output(
        ["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string", "hw.memsize", "hw.ncpu"], text=True
    ).splitlines()
    host = {"cpu": brand, "memory_bytes": int(ram), "cores": int(cores), "python": platform.python_version()}
    data = {"setup": setup(), "host": host, "boots": []}

    def trial(work, qemu, archive, pool):
        disk.application(work, args.ndk, query=True)
        require(file_sha(work / "query.efi") == QUERY, "串口查询对照程序不一致。")
        frames = screen.frames(CASE)
        expected = json_text(boot.expected(CASE))
        for number, mode in enumerate(boots(), 1):
            menu, query = MODES[mode]
            result, clock = machine.boot(work, qemu, archive, CASE, pool, menu=menu, query=query)
            require(json_text(result) == expected, f"启动行为有变，停止于第 {number} 次。")
            for i, item in enumerate(frames):
                require(file_sha(work / f"screen-{i}.ppm") == item["ppm_sha256"], "整份 PPM 不同。")
            samples = [clock[event] - clock["start"] for event in EVENTS]
            data["boots"].append([mode, *samples])
            print(
                number, mode, "frame0", round((clock["frame0"] - clock["start"]) / 1e6, 2), "ms", flush=True
            )
        data["hash_ns"] = raster(work, frames)

    boot.verify(boot.run(args, benchmark=trial))
    return data


def stats(samples):
    values = sorted(samples)
    p95 = values[(95 * len(values) - 1) // 100]
    return tuple(round(t / 1e6, 3) for t in (statistics.median(values), p95, values[-1]))


def report(data):
    print("毫秒  中位数 / P95 / 最大值。仅测虚拟机和主机校验。")
    for mode in MODES:
        print(mode)
        rows = [row[1:] for row in data["boots"] if row[0] == mode]
        before = [0] * len(rows)
        for event, col in zip(EVENTS, zip(*rows)):
            phase = [end - start for start, end in zip(before, col)]
            print(" ", event, "累计", *stats(col), "分段", *stats(phase))
            before = col
    for n, col in zip(WORKERS, zip(*data["hash_ns"])):
        print(f"RGB 16 段  池大小 {n}" if n else "RGB 16 段  主线程", *stats(col))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--verify", type=Path)
    parser.add_argument("--output", type=Path)
    boot.inputs(parser)
    parser.set_defaults(frames=None)
    args = parser.parse_args()
    if args.output:
        require(args.run and not os.path.lexists(args.output), "仅实跑可写入全新文件。")
    data = measure(args) if args.run else read_json(args.verify or SAVED)
    verify(data)
    if args.output:
        publish(args.output, json_text(data))
    report(data)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, Problem, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
