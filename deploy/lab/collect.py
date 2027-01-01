"""Collect completed trials of this exact portable build into a new, verified directory."""

import argparse
import hashlib
from pathlib import Path

from deploy import assets, bundle, pack
from deploy.common import (
    file_sha,
    json_text,
    new_dir,
    publish,
    read_json,
    regular,
    require,
)
from deploy.lab import release, verify


def checked_record(kind, data):
    if kind == "android":
        device = data["device"]
        profile = "low-memory" if device["ram_mib"] == 3072 else device["renderer"]
        title = data["preflight"]["selected"]
        pages = device["page_bytes"]
        require(profile in ("host", "swiftshader", "low-memory"), "unexpected graphics profile")
        require(title in ("iPadOS", "macOS") and pages in (4096, 16384), "unexpected Android trial")
        verify.android(data, profile, title, pages)
        prefix = "16k-" if pages == 16384 else ""
        return f"android-{prefix}{profile}-{title.lower()}.json"
    if kind == "desktop":
        track = data["track"]
        require(track in ("stable", "edge"), "unexpected desktop track")
        verify.desktop(data, track)
        return "desktop-" + track + ".json"
    raw = dict(bundle.LOCK, base_inventory=data["base_inventory"], userspace=data["userspace"])
    verify.exact(data, verify.linux(raw), "userspace")
    return "linux.json"


def collect(runs, cache, dest):
    digest = hashlib.sha256(pack.build()).hexdigest()
    records = {}
    for kind, filename in (("android", "android"), ("desktop", "desktop"), ("deps", "linux")):
        for result in sorted(runs.glob(f"deploy-{kind}-*/{filename}.json")):
            tool = result.with_name("yingtian.pyz")
            if result.parent.is_symlink() or not regular(tool) or file_sha(tool) != digest:
                continue
            data = read_json(result)
            name = checked_record(kind, data)
            text = json_text(data)
            require(records.setdefault(name, text) == text, "inconsistent repeats for " + name)
    require(len(records) == 15, f"expected 12 Android and 3 Linux runs of {digest}, found {len(records)}")
    records["idroid-release.json"] = json_text(release.inspect(cache))
    new_dir(dest)
    for name, text in records.items():
        publish(dest / name, text)
    publish(dest / "portable.sha256", digest + "  yingtian.pyz\n")
    verify.verify(dest)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--runs", type=Path, default=Path(".work/results"))
    p.add_argument("--cache", type=Path, default=assets.DEFAULT_CACHE)
    p.add_argument("--dest", type=Path, required=True)
    args = p.parse_args()
    collect(args.runs, args.cache, args.dest)
