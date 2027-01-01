"""Boot a private arm64 virt machine. Only raw images from this lab are attached."""
import os
import platform
import shutil
import subprocess
import time

from build import VM, WORK


def acceleration():
    if platform.machine().lower() in ("arm64", "aarch64"):
        if platform.system() == "Darwin":
            return "hvf"
        if os.access("/dev/kvm", os.R_OK | os.W_OK):
            return "kvm"
    raise SystemExit("The VM lab requires ARM64 with HVF or KVM. Use replay.py on other hosts.")


def emulator():
    env = dict(os.environ)
    for key in list(env):
        if key.startswith("DYLD_"):
            env.pop(key)
    local = WORK / "tools"
    bundled = local / "runtime/bin/qemu-system-aarch64"
    if bundled.is_file():
        env["DYLD_LIBRARY_PATH"] = str(local / "runtime/lib")
        return [str(bundled), "-L", str(local / "runtime/share/qemu")], env
    binary = shutil.which("qemu-system-aarch64")
    if not binary:
        raise SystemExit("qemu-system-aarch64 is required. See docs/vm.md.")
    return [binary], env


def blank_file(path, mib):
    with path.open("xb") as f:
        f.truncate(mib * 1024 * 1024)


def boot(run, phase, accel, timeout, image_dir=VM, output_mib=32, panel=False, gpu_no_reset=None,
         *, packages=False):
    args, env = emulator()
    width, height = (3408, 2272) if panel else (1440, 960)
    args += ["-no-user-config", "-nodefaults", "-no-reboot", "-display", "none",
             "-monitor", "none", "-serial", "stdio", "-nic", "none",
             "-machine", "virt,gic-version=3", "-accel", accel,
             "-cpu", "max" if accel == "tcg" else "host", "-smp", "4", "-m", "5632M",
             "-kernel", str(image_dir / "Image"), "-initrd", str(image_dir / "initramfs.gz"),
             "-append", f"console=ttyAMA0 rdinit=/init panic=3 loglevel=4 yingtian_lab=1 phase={phase}"]
    output = run / (phase + ".tar")
    blank_file(output, output_mib)
    disks = [("arch", VM / "arch.tar"), ("input", run / "input.tar"),
             ("home", run / "home.img"), ("output", output)]
    if packages:
        disks.append(("packages", run / "packages.tar"))
    for i, (name, path) in enumerate(disks):
        if not path.is_file() or path.is_symlink() or path.stat().st_size % 512:
            raise ValueError(path)
        file = str(path).replace(",", ",,")
        args += ["-drive", f"if=none,file={file},format=raw,id=d{i},readonly={'off' if i in (2, 3) else 'on'}",
                 "-device", f"virtio-blk-pci,drive=d{i},serial=lab-{name}"]
    gpu = f"virtio-gpu-pci,xres={width},yres={height}"
    if gpu_no_reset is not None:
        # Use the same PCIe topology on both sides of the suspend control.
        args += ["-device", "pcie-root-port,id=labgpu,chassis=1,slot=1"]
        gpu += ",bus=labgpu,x-pcie-pm-no-soft-reset=" + ("on" if gpu_no_reset else "off")
    args += ["-device", "virtio-rng-pci", "-device", gpu,
             "-device", "virtio-keyboard-pci", "-device", "virtio-tablet-pci"]
    stamp = time.monotonic()
    log = run / (phase + ".log")
    with log.open("wb") as f:
        status = subprocess.run(args, env=env, stdin=subprocess.DEVNULL, stdout=f,
                                stderr=subprocess.STDOUT, timeout=timeout).returncode
    data = log.read_text(errors="replace")
    print(phase, "status", status, "elapsed %.1fs" % (time.monotonic() - stamp), flush=True)
    if status != 0 or "LAB_SUCCESS" not in data or "LAB_FAILURE" in data:
        raise SystemExit("Guest check failed. See " + str(log))
