"""Mesa controls for a CPU-only virtual GPU. Called only in the lab guest."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess

from clockcheck import guard, require, until

SOCKET = Path("/run/venus/vtest.sock")
ICD = "/usr/share/vulkan/icd.d/"
LOCAL = {"VK_DRIVER_FILES": ICD + "lvp_icd.json"}
VTEST = {"VK_DRIVER_FILES": ICD + "virtio_icd.json", "VTEST_SOCKET_NAME": str(SOCKET), "VN_DEBUG": "vtest"}
ZINK = {"MESA_LOADER_DRIVER_OVERRIDE": "zink", "GALLIUM_DRIVER": "zink"}
TARGET = ["bash", "/run/mali-run"]
CPU_TARGET = [*TARGET, "env", "LIBGL_ALWAYS_SOFTWARE=1"]
PIXELS = "/run/pixels"
BASE = {"LANG": "C.UTF-8", "PATH": "/usr/bin", "HOME": "/tmp", "XDG_RUNTIME_DIR": "/run/venus"}
PACKAGES = Path("/lab/mobile")


def run_as(server=False):
    # The stock guest udev rule assigns /dev/udmabuf to kvm. No KVM device
    # exists in this virtual machine. Give only the software server that group.
    require(not Path("/dev/kvm").exists(), "Unexpected KVM device")
    groups = "render,video,kvm" if server else "render,video"
    return ["setpriv", "--reuid=nobody", "--regid=nobody", "--groups=" + groups, "--no-new-privs"]


def execute(command, env, server=False, data="", strict=True):
    p = subprocess.run([*run_as(server), *command], env={**BASE, **env}, input=data,
                       cwd="/", capture_output=True, text=True, timeout=10)
    if strict and p.returncode:
        raise RuntimeError(f"{command[-1]} exited {p.returncode} {p.stderr[-550:]}")
    return p


def setup(source):
    guard(("plain", "shared", "resume"))
    SOCKET.parent.mkdir(mode=0o700)
    os.chown(SOCKET.parent, 65534, 65534)
    path = source / "default/android/xring-o3"
    launcher = path / "usr/local/bin/mali-run"
    shutil.copyfile(launcher, "/run/mali-run")
    for name, libs in (("share", ["-lvulkan"]), ("pixels", ["-lEGL", "-lGLESv2"])):
        subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", f"/lab/guest/{name}.c",
                        *libs, "-o", "/run/" + name], check=True, timeout=20)


def install_clients():
    guard(("plain", "shared", "resume"))
    for pattern in ("mesa-venus-android-*.zst", "vulkan-virtio-android-*.zst"):
        pkg, = (PACKAGES / "omarchy").glob(pattern)
        subprocess.run(["bsdtar", "-xf", str(pkg), "-C", "/", "usr"], check=True, timeout=30)
    subprocess.run(["ldconfig"], check=True, timeout=10)


def android_interpreter():
    # Inspect the actual package without loading it or any Android libraries.
    guard(("plain", "shared"))
    pkg, = (PACKAGES / "omarchy").glob("virglrenderer-android-*.zst")
    binary = Path("/run/venus-android.elf")
    with binary.open("xb") as out:
        subprocess.run(["bsdtar", "-xOf", str(pkg), "usr/lib/loa/virgl_test_server"],
                       stdout=out, check=True, timeout=15)
    headers = subprocess.check_output(["readelf", "-l", binary], text=True, timeout=5)
    loader, = re.findall(r"Requesting program interpreter: (.+?)\]", headers)
    return loader


@contextmanager
def service():
    guard(("plain", "shared", "resume"))
    require(not SOCKET.exists(), "Stale socket")
    cmd = ["virgl_test_server", "--venus", "--no-virgl", "--no-fork",
           "--multi-clients", "--socket-path", str(SOCKET)]
    with open("/out/server.log", "a") as log, subprocess.Popen(
            [*run_as(True), *cmd], env={**BASE, **LOCAL}, cwd="/",
            stdout=log, stderr=subprocess.STDOUT) as proc:
        try:
            until(lambda: SOCKET.is_socket() or proc.poll() is not None)
            require(proc.poll() is None, "Linux Venus service failed")
            yield proc
            require(proc.poll() is None, "Linux Venus service terminated early")
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=4)
            if SOCKET.is_socket():
                SOCKET.unlink()


def vulkan(env, prefix=()):
    out = execute([*prefix, "vulkaninfo", "--summary"], env).stdout
    row = {}
    for key in ("deviceType", "deviceName", "driverName"):
        value, = re.findall(r"^\s*" + key + r"\s*=\s*(.+)$", out, re.MULTILINE)
        row[key] = value.strip()
    return row


def parse(lines):
    result = {"frames": []}
    for line in lines:
        if line.startswith(("renderer=", "version=")):
            key, value = line.split("=", 1)
            result[key] = value
        else:
            match = re.fullmatch(r"frame=(\d+) pixels=(\d+) mismatches=(\d+)", line)
            require(match is not None, "Unrecognized draw output")
            result["frames"].append([int(x) for x in match.groups()])
    return result


def draw(env, prefix=(), reject=False):
    p = execute([*prefix, PIXELS], env, data="NN", strict=not reject)
    if reject:
        print("Negative control", p.returncode, p.stderr[-240:], flush=True)
        return {"exit": p.returncode, "rendered": "frame=" in p.stdout,
                "failed_init": "failed=initialize" in p.stderr,
                "no_physical_device": "failed to choose pdev" in p.stderr}
    return parse(p.stdout.splitlines())


@contextmanager
def continued_client():
    # Send one more frame request only after the guest resumes. No new client,
    # texture, shader program, or Vulkan connection is created between frames.
    guard(("resume",))
    with open("/out/pixels.log", "w") as log, subprocess.Popen(
            [*run_as(), *CPU_TARGET, PIXELS, "--rgba"], cwd="/", env=BASE, bufsize=0,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as proc:
        def one_line():
            require(select.select([proc.stdout], [], [], 8)[0], "No frame from reader")
            line = proc.stdout.readline()
            require(line, "GL client exited early")
            return line.decode().strip()

        def frame():
            data = bytearray()
            size = 96 * 64 * 4
            while len(data) < size:
                require(select.select([proc.stdout], [], [], 5)[0], "RGBA timeout")
                chunk = proc.stdout.read(size - len(data))
                require(chunk, "Truncated RGBA frame")
                data.extend(chunk)
            return data

        try:
            lines = [one_line() for _ in range(3)]

            def advance():
                proc.stdin.write(b"N")
                lines.append(one_line())
                return parse(lines), frame()
            yield frame(), advance
            proc.stdin.close()
            require(proc.wait(timeout=5) == 0, "GL client shutdown error")
        finally:
            if proc.poll() is None:
                proc.kill()


def main():
    setup(Path("/source"))
    shared = "phase=shared" in Path("/proc/cmdline").read_text().split()
    cpu = {"LIBGL_ALWAYS_SOFTWARE": "1"}
    exports = {role: execute(["/run/share"], LOCAL, role == "server").stdout.strip()
               for role in ("desktop", "server")}
    result = {
        "android_server_interpreter": android_interpreter(),
        "udmabuf": Path("/dev/udmabuf").is_char_device(),
        "export": exports,
        "local": vulkan(LOCAL),
        "llvmpipe": draw({**cpu, "GALLIUM_DRIVER": "llvmpipe"}),
        "zink_local": draw({**cpu, **ZINK, **LOCAL}),
    }
    with service():
        result["linux_venus"] = vulkan(VTEST)
        if shared:
            result["zink_linux_venus"] = draw({**VTEST, **ZINK, **cpu})
        install_clients()
        result["omarchy_venus"] = vulkan({}, TARGET)
        result["default_launcher"] = draw({}, TARGET, reject=True)
        if shared:
            result["zink_omarchy_venus"] = draw({}, CPU_TARGET)
    # Allow the CPU explicitly for both probes so a missing server is the only
    # thing that changes between the negative test and the reconnect.
    if shared:
        result["no_server"] = draw({}, CPU_TARGET, reject=True)
        with service():
            result["reconnected"] = draw({}, CPU_TARGET)
    Path("/out/mobile.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result, flush=True)


if __name__ == "__main__":
    main()
