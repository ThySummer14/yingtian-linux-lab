"""Carry the lab's read-only GPU and sleep checks in the standalone tool."""

import os
import sys
import time
import zipfile
import zlib
from pathlib import Path

from .common import Problem, file_sha, read_json, regular, require


def delivery(archive):
    # A cache, a preflight check and a previous crash may all belong to other launches.
    host = archive.get("gpu-host.log")
    policy = host["display_preferences"] if host else []
    frames = host["delivery_seen"] if host else []
    if not host:
        state = "no-host"
    elif not frames:
        state = "unseen"
    elif len(policy) > 1 or len(frames) > 1 or policy == ["reader"] and frames == ["direct AHB"]:
        state = "mixed"
    elif host["status"] in ("lost", "floor", "mixed", "no_device", "incomplete"):
        state = "unstable"
    else:
        state = "reader" if frames == ["AImageReader"] else "ahb"
    return {"state": state, "policy": policy, "frames": frames}


OBSERVATIONS = {
    "no-host": "缺少 gpu-host.log。自检和历史崩溃片段不能确认这次的交付路径。",
    "unseen": "当前日志未记录交付，无法区分未出图和日志缺失。请复现一次再导出。",
    "mixed": "策略或交付读数混杂。请每次只改一项，分别导出两个新的诊断包。",
    "unstable": "看到了交付和异常信号。先排查图形服务稳定性，暂不判断路径效果。",
    "reader": "当前日志记录了 AImageReader 交付。自动选择也可能走这条路径。",
    "ahb": "当前日志记录了 direct AHB 交付。是否显示正确仍需要观察屏幕。",
}


def idroid_zip(path, compare=None):
    from_path = str(Path(__file__).resolve().parents[1] / "idroid" / "phase2")
    sys.path.insert(0, from_path)
    try:
        import report_zip

        require(regular(path), "请选择 iDroid 导出的普通 ZIP 文件。")
        data = report_zip.inspect(path)
        first = delivery(data)
        result = {"result": data, "delivery": first}
        notes = [report_zip.describe(data), OBSERVATIONS[first["state"]]]
        if compare is not None:
            require(regular(compare) and not os.path.samefile(path, compare), "请另选一份独立导出的诊断 ZIP。")
            other = report_zip.inspect(compare)
            require(file_sha(path) != file_sha(compare), "两份 ZIP 的内容完全相同。请分别导出两个独立的记录。")
            next_view = delivery(other)
            routes = first["state"], next_view["state"]
            if not all(item in ("reader", "ahb") for item in routes):
                reason = "inconclusive"
                message = "两份日志不足以比较路径。每次只复现一个场景并单独导出。"
            elif routes[0] == routes[1]:
                reason = "same-path"
                message = "两份日志记录的路径相同，无法对比两种交付路径。"
            else:
                reason = "different-paths"
                message = "两份日志记录了不同的交付路径。请对照相同画面是否出现黑条、旧帧或停顿。"
            result["comparison"] = {"second": next_view, "paths": reason}
            notes.extend(
                [
                    "",
                    "第二份诊断包",
                    report_zip.describe(other),
                    OBSERVATIONS[next_view["state"]],
                    message,
                    "无法确认是同一设备、系统版本或驱动。日志也不能证明屏幕显示正确或实际帧率。",
                ]
            )
        result["summary"] = "\n".join(notes)
        return result
    except (
        OSError,
        OverflowError,
        ValueError,
        NotImplementedError,
        RuntimeError,
        EOFError,
        zlib.error,
        zipfile.BadZipFile,
    ):
        raise Problem("无法读取 iDroid 的诊断包。请使用应用导出的原始 ZIP。") from None
    finally:
        sys.path.pop(0)


def linux_check(pair=False):
    require(sys.platform == "linux", "请把工具带到已启动的 Linux 会话里运行。")
    require(os.geteuid() != 0, "请用普通 Linux 桌面账号运行这项检查。")
    from comparison import witness

    if pair:
        require(sys.stdin.isatty(), "前后两次采样需要保持同一个交互终端。")
    initial = witness.snapshot()
    if not pair:
        return initial
    start = time.clock_gettime(time.CLOCK_BOOTTIME)
    print("第一次采样完成。手动完成一次合盖与开盖，或一次游戏启动与退出。回到此终端按回车。", file=sys.stderr)
    input()
    end = witness.snapshot()
    return {
        "before": initial,
        "after": end,
        "elapsed_seconds": round(time.clock_gettime(time.CLOCK_BOOTTIME) - start, 1),
        "comparison": witness.compare(initial, end),
    }


def review_linux(path):
    """Recalculate, never trust the comparison summary provided by a caller."""
    from comparison import witness

    obj = read_json(path)
    require(isinstance(obj, dict), "请提供双次采样 JSON。")
    allowed = {
        "profile": ("power-saver", "balanced", "performance"),
        "gpu_top": ("simple_ondemand", "performance", "powersave"),
        "policy4": ("xres", "schedutil"),
        "policy8": ("xres", "schedutil"),
    }
    expected = set(allowed) | {"gpu_min", "gpu_max", "gpu_policy", "ddr_min"}
    for name in ("before", "after"):
        sample = obj.get(name)
        require(
            isinstance(sample, dict)
            and isinstance(sample.get("power"), dict)
            and set(sample["power"]) == expected
            and isinstance(sample.get("suspend"), dict)
            and set(sample["suspend"]) == {"success", "fail"},
            "采样字段不完整。",
        )
        for key, value in {**sample["power"], **sample["suspend"]}.items():
            require(
                value is None
                or (value in allowed[key] if key in allowed else type(value) is int and 0 <= value < 10**18),
                "采样值异常。",
            )
    result = witness.compare(obj["before"], obj["after"])
    require("comparison" not in obj or result == obj["comparison"], "采样摘要与原始前后计数不一致，拒绝采信。")
    note = {
        "recorded": "系统记录了成功休眠。仍要看原窗口能否更新、首次触摸是否响应。",
        "some-failed": "内核记录了失败。请保存工作并确认恢复情况。",
        "none-recorded": "未记录到成功休眠。熄屏期间系统可能仍在运行。",
        "unknown": "计数不可读或回退，无法判断是否休眠。",
    }[result["suspend"]]
    return {**result, "summary": note}
