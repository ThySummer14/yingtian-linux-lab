"""Carry the lab's read-only GPU and sleep checks in the standalone tool."""

import os
import sys
import time
import zipfile
import zlib
from pathlib import Path

from .common import Problem, read_json, require


def idroid_zip(path):
    from_path = str(Path(__file__).resolve().parents[1] / "idroid" / "phase2")
    sys.path.insert(0, from_path)
    try:
        import report_zip

        data = report_zip.inspect(path)
        return {"result": data, "summary": report_zip.describe(data)}
    except (ValueError, NotImplementedError, RuntimeError, EOFError, zlib.error, zipfile.BadZipFile):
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
