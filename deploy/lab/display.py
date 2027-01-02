"""Build a standalone, offline companion to the deployment assistant from checked lab results."""

import argparse
import json
import sys
from pathlib import Path

from continuity.ipc import __main__ as ipc
from continuity.panel_size import __main__ as panel
from continuity.portal_orientation import __main__ as orientation
from continuity.portal_orientation import candidate
from continuity.timing import __main__ as timing
from continuity.window import __main__ as window
from deploy import VERSION, inspection, kit
from deploy.common import Problem, publish, read_json, regular, require

HERE = Path(__file__).resolve().parent
NAME = "画面实验.html"


def checked(module):
    data = read_json(module.SAVED)
    module.verify(data)
    return data


def compact(record):
    # Keep one independent row per state. No images, paths, app logs, IDs or device scans.
    runs = {}
    controls = dict.fromkeys(("plain", "commit", "complete", "swap"), 0)
    held = {}
    producers = 0
    seen = 0
    for run in record["runs"]:
        environment = f"{run['renderer']}/{run['page_bytes']}"
        for name, rows in run["cases"].items():
            fields = [list(map(int, line.split(","))) for line in rows]
            if "/control/" in name:
                controls[name.rsplit("/", 1)[1]] += fields[-1][8]
                seen += 1
            else:
                if name.endswith("/turn"):
                    held[environment + "/" + name] = fields[3:7]
                else:
                    runs[environment + "/" + name] = fields
                producers += fields[-1][8]
    require(seen == 48 and len(runs) == 96 and len(held) == 32 and producers == 512, "窗口实验记录不完整。")
    return {
        "runs": runs,
        "frames": producers,
        "controls": controls,
        "each": seen // len(controls),
        "held": held,
        "degrees": record["held_rotations"],
    }


def two_processes(reference):
    record = checked(ipc)
    ipc.compare(reference, record)
    held = {}
    transfers = stale = groups = 0
    for run in record["runs"]:
        env = f"{run['renderer']}/{run['page_bytes']}"
        for name, case in run["cases"].items():
            counts = dict(zip(record["counters"], case["counts"]))
            transfers += counts["release_fences"]
            stale += counts["stale_acks"]
            groups += 1
            if name.endswith("/turn"):
                held[env + "/" + name] = [list(map(int, row.split(","))) for row in case["rows"][3:7]]
    require(groups == 40 and len(held) == stale == 16 and transfers == 160, "跨进程记录不完整。")
    return {"held": held, "frames": transfers, "stale": stale, "groups": groups}


def dimensions(record):
    patch = {}
    for old, new in zip(record["v0.15.2"]["rows"], record["merged"]["rows"]):
        require(old[:2] == new[:2], "面板输入条件有变化。")
        patch[old[0]] = [old[1].split("@")[0], old[2], new[2]]
    return patch


def pen_diagram():
    record = checked(orientation)
    guard = checked(candidate)
    change = guard["changes"]["swap_90"]
    w, h = orientation.PORTRAIT
    # Translate both the logical monitor and the trace to the origin, and
    # show them at 2x scale. The uniform transform leaves clipping unchanged.
    points = [[x * w // 16, y * h // 16] for x, y in record["stroke"]]
    views = {}
    for key, row in (
        ("swap", change["before"]),
        ("patch", change["after"]),
        ("cold", record["results"]["gnome"]["cold_90"]),
    ):
        bw, bh = row[3:5]
        outside = sum(not (0 <= x < bw and 0 <= y < bh) for x, y in points)
        require([len(points), outside] == row[-2:], "模拟笔迹与转屏记录不一致。")
        views[key] = [bw, bh, outside]
    return {"points": points, "views": views, "window": [w, h]}


def render(in_kit=False):
    reference = checked(window)
    data = compact(reference)
    data["split"] = two_processes(reference)
    data["panel"] = dimensions(checked(panel))
    data["pen"] = pen_diagram()
    data["sizes"] = window.SIZES
    data["symptoms"] = {key: inspection.symptom(key) for key in inspection.CASES}
    data["version"] = VERSION
    data["entry"] = "python3 yingtian.pyz" if in_kit else "python3 -m deploy"
    data["timing"] = len(checked(timing)["windows_ns"])
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    template = (HERE / "display.html").read_text(encoding="utf-8")
    entry = '<a href="预览.html">返回部署预览</a>' if in_kit else ""
    require(template.count("@@DATA@@") == template.count("@@PREVIEW@@") == 1, "显示实验页面模板异常。")
    return template.replace("@@PREVIEW@@", entry).replace("@@DATA@@", payload).encode()


def write(folder, output, check):
    if folder is not None:
        kit.verify(folder)
        output = folder / NAME
    else:
        require(output.suffix.lower() == ".html", "请指定新的 HTML 文件。")
    data = render(folder is not None)
    if check:
        require(
            regular(output) and output.stat().st_size == len(data) and output.read_bytes() == data,
            "页面缺失或与已核对的实验结果不符。",
        )
    else:
        publish(output, data)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--kit", type=Path, help="existing Yingtian kit to check before adding the companion")
    target.add_argument("--output", type=Path, help="new standalone .html file")
    parser.add_argument("--check", action="store_true", help="compare the existing page only")
    args = parser.parse_args()
    output = write(args.kit, args.output, args.check)
    print(("已核对 " if args.check else "已生成 ") + str(output))
    print("页面使用实验记录与参考图案。未连接平板。")


if __name__ == "__main__":
    try:
        main()
    except (Problem, OSError, ValueError) as exc:
        sys.exit(str(exc))
