#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read four pinned public attachments locally and emit only previously defined counters."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import statistics
import zipfile

LABELS = ("5241", "5241-followup", "5637-a", "5637-b")
FIELDS = ("M367FC", "yingtian", "iPad14,1", "27.2.1", "24B156", "1a7bdada", "0.13.0")
COUNTERS = ("decode-refused", "command-buffers-failed-invalid-resource")
LOGS = ("device.txt", "ikernel.log", "ikernel-icon-fault-session.log",
        "gpu-host.log", "gpu-host-full-session.log", "gpu-host-early-boot-fields-absent.log")
ERROR = b"Failed to create a flatten representation of the finalized icon"
HANDOFF = re.compile(
    rb"the display: (\d+) frames to the app in ([0-9.]+) s "
    rb"\((\d+) presents asked, (\d+) released, (\d+) dropped,"
)


def read_zip(key, path, expected):
    with path.open("rb") as f:
        raw = f.read(5_000_001)
    digest = hashlib.sha256(raw).hexdigest()
    if (len(raw) > 5_000_000 or len(raw) != expected["size"] or digest != expected["sha256"]):
        raise ValueError(key + " unrecognized input")
    allowed = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        if len(z.infolist()) > 60:
            raise ValueError(key + " unexpected file count")
        for info in z.infolist():
            name = info.filename.rsplit("/", 1)[-1]
            if name.endswith(".ips") and name.startswith("HelloPosterExtension-"):
                name = "guest.ips"
            if name not in LOGS and name != "guest.ips":
                continue
            if name in allowed or info.file_size > 3_000_000:
                raise ValueError(key + " unexpected member")
            allowed[name] = z.read(info)
    return key, allowed, {"size": len(raw), "sha256": digest}


def metrics(buf):
    # These are transfers to an Android app. They do not measure panel scan-out.
    rows = []
    for match in HANDOFF.finditer(buf):
        n, dt, requested, released, dropped = match.groups()
        if float(dt) > 0:
            rows.append([int(n), float(dt), int(requested), int(released), int(dropped)])
    peaks = [row[0] / row[1] for row in rows]
    typical = [r[0] / r[1] for r in rows if 0.95 <= r[1] <= 1.05]
    snapshots = [s for s in buf.splitlines() if b"degradation counts:" in s]
    counters = {}
    for field in COUNTERS:
        vals = re.findall(rb"\b" + field.encode() + rb"\s+([0-9]+)", snapshots[-1] if snapshots else b"")
        counters[field] = int(vals[-1]) if vals else None
    return {
        "summary_lines": buf.count(b"frames to the app in "), "parsed": len(rows),
        "app_handoff_samples": rows, "max_rate_all": round(max(peaks), 3) if peaks else None,
        "near_one_second": len(typical), "near_one_second_at_least_60": sum(r >= 60 for r in typical),
        "near_one_second_at_least_90": sum(r >= 90 for r in typical),
        "near_one_second_median": round(statistics.median(typical), 3) if typical else None,
        "near_one_second_max": round(max(typical), 3) if typical else None,
        "snapshots": len(snapshots), "last_snapshot": counters
    }


def inspect(paths):
    evidence = Path(__file__).resolve().parent / "data/ipad-evidence.json"
    expected = json.loads(evidence.read_text(encoding="utf-8"))["archives"]
    data = [read_zip(label, path, expected[label]) for label, path in zip(LABELS, paths)]
    records = {k: result for k, _, result in data}
    logs = {k: files for k, files, _ in data}
    for key, files in logs.items():
        records[key]["markers"] = {
            n: [s for s in FIELDS if s.encode() in buf]
            for n, buf in files.items() if n in ("device.txt", "guest.ips")
        }
        records[key]["icon_errors"] = {
            n: buf.count(ERROR) for n, buf in files.items() if n.startswith("ikernel")}
    baseline = logs["5241"]["gpu-host.log"]
    whole = logs["5241-followup"]["gpu-host-full-session.log"]
    early = logs["5241-followup"]["gpu-host-early-boot-fields-absent.log"]
    return {
        "archives": records,
        "same_5637_attachment": records["5637-a"]["sha256"] == records["5637-b"]["sha256"],
        "full_starts_with_baseline": whole.startswith(baseline),
        "full_starts_with_early": whole.startswith(early),
        "columns": ["app_frames", "duration_seconds", "presents_requested", "released", "dropped"],
        "5241_initial": metrics(baseline), "5241_full": metrics(whole),
        "5637": metrics(logs["5637-a"]["gpu-host.log"])
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="复查已下载到本地的四份公开附件，不联网，不写出原始数据。")
    p.add_argument("archives", nargs=4, type=Path, help="依次传入 #5241、补充、#5637 第一份和第二份")
    args = p.parse_args()
    try:
        result = inspect(args.archives)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        p.error("输入不符。四个文件的内容、顺序及 SHA-256 需要和快照一致。")
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
