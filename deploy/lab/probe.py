"""Run user commands after changing root and dropping all elevated IDs, only in QEMU."""

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from clockcheck import guard, require

ROOT = Path("/scratch/tree")


def child_setup():
    os.chroot(ROOT)
    os.chdir("/")
    os.setgroups([])
    os.setgid(65534)
    os.setuid(65534)


def main():
    guard(("shared",))
    require(
        Path("/sys/block/vde/serial").read_text().strip() == "lab-packages" and ROOT.is_dir(),
        "lab disk expected",
    )
    output = Path("/out/mobile.json")
    report = json.loads(output.read_text())
    require(
        sum(report["userspace"]["verified"].values()) == len(report["packages"]) > 0,
        "uncorroborated package set",
    )
    probes = {
        "shell": ["bash", "--noprofile", "--norc", "-c", "test $UID = 65534 && echo shell-ok"],
        "python": [
            "python3",
            "-IB",
            "-c",
            "import os,sys; assert os.getuid()==65534; print(sys.version.split()[0])",
        ],
        "git": ["git", "--version"],
        "nvim": ["nvim", "--version"],
        "hyprland": ["Hyprland", "--version"],
        "wifi_cli": ["nmcli", "--version"],
        "terminal": ["tmux", "-V"],
    }
    # The initial tree contains only /usr. Model one device explicitly in this VM.
    null = ROOT / "dev/null"
    require(
        not null.exists() and not null.is_symlink() and not (ROOT / "dev").is_symlink(),
        "expected empty guest /dev",
    )
    null.touch(exist_ok=False)
    subprocess.run(["mount", "--bind", "/dev/null", null], check=True)
    workflow = """set -eu
cd /tmp
git init -q --template= sample
cd sample
printf 'print(6 * 7)\n' > readme.py
nvim -u NONE -i NONE --headless readme.py '+call append(0, "# checked")' '+write' '+quit'
grep -q '^# checked$' readme.py
test "$(python3 -IB readme.py)" = 42
git add readme.py
git ls-files --error-unmatch readme.py
"""
    probes["edit_run_stage"] = ["bash", "--noprofile", "--norc", "-c", workflow]
    results = {}
    for name, args in probes.items():
        try:
            p = subprocess.run(
                ["/usr/bin/" + args[0], *args[1:]],
                env={"PATH": "/usr/bin", "HOME": "/tmp", "LANG": "C.UTF-8"},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=16,
                preexec_fn=child_setup,
                check=False,
            )
            results[name] = {"exit": p.returncode, "output": bool(p.stdout.strip())}
            print(name, p.returncode, (p.stdout or p.stderr)[:120], file=sys.stderr)
        except (OSError, subprocess.SubprocessError) as exc:
            results[name] = {"exit": None, "output": False}
            print(name, type(exc).__name__, file=sys.stderr)
    tool = ROOT / "tmp/yingtian.pyz"
    with tool.open("xb") as f:
        f.write(Path("/lab/data/yingtian.pyz").read_bytes())

    def graphics(negative):
        env = {
            "PATH": "/usr/bin",
            "HOME": "/tmp",
            "LANG": "C.UTF-8",
            "XDG_RUNTIME_DIR": "/tmp",
            "LIBGL_ALWAYS_SOFTWARE": "1",
            "VK_DRIVER_FILES": "/usr/share/vulkan/icd.d/lvp_icd.json",
        }
        if negative:
            env.update(VK_DRIVER_FILES="/missing.json", __EGL_VENDOR_LIBRARY_FILENAMES="/missing.json")
        proc = subprocess.run(
            ["/usr/bin/python3", "-IB", "/tmp/yingtian.pyz", "linux-graphics", "--json"],
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=65,
            preexec_fn=child_setup,
            check=False,
        )
        print(
            "graphics",
            negative,
            proc.returncode,
            (proc.stdout or proc.stderr)[:400],
            file=sys.stderr,
            flush=True,
        )
        return {"exit": proc.returncode, "result": json.loads(proc.stdout)}

    report["userspace"]["graphics"] = {"cpu": graphics(False), "unavailable": graphics(True)}
    # Only try the actual loader in this disposable, signed userspace after dropping IDs.
    code = """import ctypes
try:
    ctypes.CDLL('/usr/lib/libvulkan_virtio.so')
    print('loaded')
except OSError as exc:
    print('missing-3' if 'libdisplay-info.so.3:' in str(exc) else 'failed')
"""
    load = subprocess.run(
        ["/usr/bin/python3", "-IB", "-c", code],
        env={"PATH": "/usr/bin", "HOME": "/tmp", "LANG": "C.UTF-8"},
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=10,
        preexec_fn=child_setup,
        check=True,
    )
    report["userspace"]["loader"] = load.stdout.decode().strip()
    print("Venus loader", report["userspace"]["loader"], file=sys.stderr, flush=True)
    subprocess.run(["umount", null], check=True)
    report["userspace"]["probes"] = results
    output.write_text(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
