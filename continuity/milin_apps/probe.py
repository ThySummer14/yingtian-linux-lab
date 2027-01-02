"""This supervisor runs only inside the guarded ARM64 VM. Never run the app as root."""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clockcheck import guard, require


def sandbox():
    os.chroot("/scratch/tree")
    os.chdir("/tmp/work")
    os.setgroups([])
    os.setgid(65534)
    os.setuid(65534)


def main():
    guard(("shared",))
    require(Path("/sys/block/vde/serial").read_text().strip() == "lab-packages", "Missing package disk")
    run = subprocess.run(
        ["/usr/bin/python3", "-IBu", "/app.py"],
        preexec_fn=sandbox,
        check=False,
        timeout=360,
        env={
            "PATH": "/usr/bin:/bin",
            "LC_ALL": "C.UTF-8",
            "XDG_RUNTIME_DIR": "/tmp/runtime",
            "HOME": "/tmp/home",
            "TMPDIR": "/tmp/work",
            "GIT_CONFIG_NOSYSTEM": "1",
            "LIBGL_ALWAYS_SOFTWARE": "1",
            "GALLIUM_DRIVER": "llvmpipe",
            "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json",
            "VK_DRIVER_FILES": "/usr/share/vulkan/icd.d/lvp_icd.json",
        },
        stdout=subprocess.PIPE,
    )
    require(not run.returncode and 0 < len(run.stdout) < 16384, "Guest user failed")
    doc = json.loads(run.stdout)
    Path("/out/mobile.json").write_text(json.dumps(doc, allow_nan=False))


if __name__ == "__main__":
    main()
