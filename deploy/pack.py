"""Deterministic single-file distribution. Do not include SDKs, apps or lab caches."""

import argparse
import hashlib
import io
import zipfile
from pathlib import Path

from .common import publish, regular, require

ROOT = Path(__file__).resolve().parents[1]
MODULES = (
    "__init__",
    "__main__",
    "assets",
    "backup",
    "bundle",
    "common",
    "device",
    "diagnostics",
    "graphics",
    "guide",
    "install",
    "kit",
    "linkage",
    "milin",
    "inspection",
    "pack",
    "plan",
    "report",
    "samples",
    "session_gpu",
    "wayland_trace",
)
LIBS = ("diagnose.py", "report_zip.py", "driver_profile.py", "vk_report.py", "LICENSE")


def build():
    archive_path = getattr(__loader__, "archive", None)
    if archive_path is not None:
        path = Path(archive_path)
        require(
            regular(path) and path.suffix == ".pyz" and path.stat().st_size < 4 * 1024**2,
            "找不到原始单文件工具。",
        )
        return path.read_bytes()
    paths = [
        *(f"deploy/{s}.py" for s in MODULES),
        "deploy/catalog.json",
        "deploy/o3.json",
        "deploy/template.html",
        "deploy/screen.html",
        "deploy/arch.json",
        "deploy/linux.lock.json",
        "deploy/lab/packages.json",
        "comparison/witness.py",
        *(f"continuity/{key}.py" for key in ("android", "eligibility", "vulkan", "crosscheck")),
        *(f"idroid/phase2/{s}" for s in LIBS),
    ]
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as app:

        def add(name, data):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            app.writestr(info, data)

        add("__main__.py", b"from deploy.__main__ import main\nraise SystemExit(main())\n")
        for package in ("comparison", "continuity", "idroid", "idroid/phase2"):
            add(f"{package}/__init__.py", b"")
        for name in sorted(paths):
            path = ROOT / name
            require(regular(path), "Missing source " + name)
            add(name, path.read_bytes())
    return archive.getvalue()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    dest = p.parse_args().output
    data = build()
    publish(dest, data)
    print(hashlib.sha256(data).hexdigest(), dest.name)


if __name__ == "__main__":
    main()
