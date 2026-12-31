"""Kernel counters and an independent heartbeat in the diskless lab VM."""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
import time

POWER = Path("/sys/power")
RTC = Path("/sys/class/rtc/rtc0")
STATS = POWER / "suspend_stats"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def guard(phases):
    cmdline = Path("/proc/cmdline").read_text().split()
    require(os.getuid() == 0 and "yingtian_lab=1" in cmdline
            and sum("phase=" + phase in cmdline for phase in phases) == 1
            and os.uname().release.endswith("-yingtian-lab-suspend")
            and Path("/lab/guest/clockcheck.py").is_file()
            and subprocess.check_output(["stat", "-f", "-c", "%T", "/"], text=True).strip() == "tmpfs"
            and all(Path("/sys/block", drive, "serial").read_text().strip() == serial
                    for drive, serial in zip(("vda", "vdb", "vdc", "vdd"),
                                             ("lab-arch", "lab-input", "lab-home", "lab-output"))),
            "Refusing to run outside the lab")


def until(test, timeout=8):
    deadline = time.monotonic() + timeout
    while not test():
        if time.monotonic() > deadline:
            raise RuntimeError("Guest marker timed out")
        time.sleep(.03)


def rtc_irq():
    lines = Path("/proc/interrupts").read_text().splitlines()
    ncpu = len(lines[0].split())
    timer, = [s for s in lines if s.rstrip().endswith("rtc-pl031")]
    number, fields = timer.split(":", 1)
    return int(number), sum(map(int, fields.split()[:ncpu]))


def count(stat):
    return int((STATS / stat).read_text())


@contextmanager
def heartbeat():
    # A different process continues to tick during ordinary sleep(). It should
    # stop making progress during system suspend regardless of the guest clock.
    code = "import os,time\nwhile True:\n os.write(1,b'.')\n time.sleep(.05)"
    child = subprocess.Popen([sys.executable, "-I", "-c", code], stdout=subprocess.PIPE, bufsize=0)
    try:
        require(child.stdout.read(1) == b".", "No heartbeat")
        os.set_blocking(child.stdout.fileno(), False)

        def ticks():
            require(child.poll() is None, "Heartbeat stopped")
            return len(child.stdout.read(8192) or b"")
        yield ticks
    finally:
        child.terminate()
        child.wait(timeout=2)
        child.stdout.close()


def awake_control():
    guard(("power", "resume"))
    with heartbeat() as ticks:
        before = count("success")
        time.sleep(.8)
        return {"continued": ticks() >= 8, "suspend_delta": count("success") - before}


def suspend(action=None, seconds=4):
    """Wake this VM by PL031. A successful API call alone is insufficient."""
    guard(("power", "resume"))
    require((POWER / "mem_sleep").read_text().strip() == "[s2idle]" and
            "freeze" in (POWER / "state").read_text().split()
            and (RTC / "device/power/wakeup").read_text().strip() == "enabled",
            "No suspend-to-idle or wake alarm")
    alarm = RTC / "wakealarm"
    success, failure = count("success"), count("fail")
    irq, initial = rtc_irq()
    with heartbeat() as ticks:
        alarm.write_text("0")
        alarm.write_text("+" + str(seconds))
        require(int(alarm.read_text()) > int((RTC / "since_epoch").read_text()), "RTC not armed")
        start = time.clock_gettime(time.CLOCK_BOOTTIME)
        start_mono = time.monotonic()
        ticks()
        if action is None:
            (POWER / "state").write_text("freeze")
        else:
            action()
        duration = time.clock_gettime(time.CLOCK_BOOTTIME) - start
        monotonic_delta = time.monotonic() - start_mono
        progressed = ticks()
        time.sleep(.24)
        alive = ticks() >= 2
    final_irq, final = rtc_irq()
    print("RTC trial", round(duration, 2), round(monotonic_delta, 2), "ticks", progressed, flush=True)
    return {
        "state": "s2idle", "alarm_seconds": seconds,
        "success": count("success") - success, "failures": count("fail") - failure,
        "rtc_interrupt": final - initial,
        "rtc_woke_guest": irq == final_irq == int((POWER / "pm_wakeup_irq").read_text()),
        "heartbeat_paused": duration - .05 * progressed >= 1.5,
        "heartbeat_resumed": alive,
    }
