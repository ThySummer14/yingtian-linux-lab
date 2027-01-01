"""Real libinput, two independent uinput device models, no host inputs or screen."""

import os
import shutil
import subprocess
import time
from pathlib import Path

import witness
from clockcheck import guard, require
from common import DHH, command
from evdev import AbsInfo, UInput
from evdev import ecodes as ev

WORK = Path("/run/linux-build")
DEVICE = DHH / "xiaomi-yingtian"


def axis(code, size, resolution=0):
    return code, AbsInfo(0, 0, size, 0, 0, resolution)


def pad(name="Xiaomi Touch"):
    axes = [
        axis(ev.ABS_X, 5400, 50),
        axis(ev.ABS_Y, 3100, 50),
        axis(ev.ABS_MT_SLOT, 4),
        axis(ev.ABS_MT_TRACKING_ID, 65535),
        axis(ev.ABS_MT_POSITION_X, 5400, 50),
        axis(ev.ABS_MT_POSITION_Y, 3100, 50),
        axis(ev.ABS_MT_PRESSURE, 65535),
        axis(ev.ABS_MT_TOOL_TYPE, 2),
    ]
    keys = [ev.BTN_LEFT, ev.BTN_TOUCH, ev.BTN_TOOL_FINGER, ev.BTN_TOOL_DOUBLETAP]
    return UInput(
        {ev.EV_ABS: axes, ev.EV_KEY: keys},
        name=name,
        vendor=0x15D9,
        product=0xA1,
        bustype=ev.BUS_VIRTUAL,
        input_props=[ev.INPUT_PROP_POINTER, ev.INPUT_PROP_BUTTONPAD],
    )


def stroke(device, fingers, pressure=25, palm=False):
    key = ev.BTN_TOOL_FINGER if fingers == 1 else ev.BTN_TOOL_DOUBLETAP
    for frame in range(15):
        down = int(frame != 14)
        device.write(ev.EV_KEY, ev.BTN_TOUCH, down)
        device.write(ev.EV_KEY, key, down)
        for i in range(fingers):
            device.write(ev.EV_ABS, ev.ABS_MT_SLOT, i)
            if frame in (0, 14):
                device.write(ev.EV_ABS, ev.ABS_MT_TRACKING_ID, 100 + i if down else -1)
            if down:
                device.write(ev.EV_ABS, ev.ABS_MT_TOOL_TYPE, 2 if palm and i else 0)
                device.write(ev.EV_ABS, ev.ABS_MT_POSITION_X, 2100 + i * 900)
                device.write(ev.EV_ABS, ev.ABS_MT_POSITION_Y, 700 + frame * 77)
                device.write(ev.EV_ABS, ev.ABS_MT_PRESSURE, pressure)
        if down:
            device.write(ev.EV_ABS, ev.ABS_X, 2100)
            device.write(ev.EV_ABS, ev.ABS_Y, 700 + frame * 77)
        device.syn()
        time.sleep(0.009)


def pen(product, button=False, res=0):
    keys = [ev.BTN_TOUCH, ev.BTN_TOOL_PEN] + ([ev.BTN_STYLUS] if button else [])
    axes = [axis(ev.ABS_X, 227199, res), axis(ev.ABS_Y, 340799, res), axis(ev.ABS_PRESSURE, 8191)]
    return UInput(
        {ev.EV_ABS: axes, ev.EV_KEY: keys},
        vendor=0x06C2,
        product=product,
        bustype=0,
        name="Xiaomi_Touch_Stylus_Input_0_0",
        input_props=[ev.INPUT_PROP_DIRECT],
    )


def ink(device):
    for frame, pressure in enumerate((0, 0, 1100, 2300, 6500, 6800, 0, 0)):
        device.write(ev.EV_KEY, ev.BTN_TOOL_PEN, int(frame < 7))
        device.write(ev.EV_KEY, ev.BTN_TOUCH, int(pressure > 0))
        device.write(ev.EV_ABS, ev.ABS_X, 110000 + frame * 1000)
        device.write(ev.EV_ABS, ev.ABS_Y, 170000)
        device.write(ev.EV_ABS, ev.ABS_PRESSURE, pressure)
        device.syn()
        time.sleep(0.012)


def probe(device, preload, action, *args):
    env = dict(os.environ)
    if preload:
        env["LD_PRELOAD"] = str(WORK / "o3-nopressure")
    with subprocess.Popen(
        [WORK / "peripheral", device.device.path],
        stdout=subprocess.PIPE,
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    ) as p:
        row = p.stdout.readline().split()
        if not row:
            raise RuntimeError(p.stderr.read()[-350:])
        resolution, accepted, pointer, tablet = map(int, row)
        action(device, *args)
        time.sleep(0.035)
        out, err = p.communicate("done\n", timeout=5)
        require(p.returncode == 0, f"libinput failed {p.returncode}: {err[-300:]}")
    flags = [bool(int(i)) for i in out.split()]
    require(len(flags) == 6, "Incomplete libinput events")
    if action == stroke:
        return {
            "pressure_resolution": resolution,
            "accepted": bool(accepted),
            "pointer": bool(pointer),
            "moved": flags[0],
            "scrolled": flags[1],
        }
    return {
        "x_resolution": device.device.absinfo(ev.ABS_X).resolution,
        "accepted": bool(accepted),
        "tablet": bool(tablet),
        "down": flags[2],
        "up": flags[3],
        "light": flags[4],
        "hard": flags[5],
    }


def activation():
    """Compare a missing initial database, an existing generic database and cold startup."""

    def restart():
        # Only PID 1's disposable lab instance is running here, with no host passthrough.
        command("udevadm", "control", "--exit")
        command("/usr/lib/systemd/systemd-udevd", "--daemon")

    def check():
        with pen(0xDEAD) as device:
            command("udevadm", "settle")
            node = Path(device.device.path).name
            alias = (Path("/sys/class/input") / node / "device/modalias").read_text().strip()
            data = command("systemd-hwdb", "query", "evdev:" + alias)
            x = device.device.absinfo(ev.ABS_X).resolution
            command(
                "udevadm",
                "trigger",
                "--action=change",
                "--subsystem-match=input",
                "--sysname-match=" + node,
                "--settle",
            )
            return {
                "lookup": "EVDEV_ABS_00=::1212" in data,
                "hotplug": x,
                "udev_hint": witness.input_hints(Path("/"))["pen"],
                "after_change": device.device.absinfo(ev.ABS_X).resolution,
            }

    require(
        not any(Path(name).exists() for name in ("/etc/udev/hwdb.bin", "/usr/lib/udev/hwdb.bin")),
        "The missing-initial-database control needs a fresh root",
    )
    report = {}
    db = Path("/etc/udev/hwdb.d/61-evdev-xiaomi-stylus.hwdb")
    for case in ("no_initial_index", "generic_initial_index"):
        if case == "generic_initial_index":
            temporary = db.with_suffix(".inactive")
            db.rename(temporary)
            command("systemd-hwdb", "update")
            restart()
            command("udevadm", "settle")
            temporary.rename(db)
        command("systemd-hwdb", "update")
        command("udevadm", "control", "--reload-rules")
        command("udevadm", "settle")
        report[case] = check()
    restart()
    report["indexed_at_start"] = check()
    return report


def run():
    guard(("shared",))
    command("gcc", "-O2", "-Wall", "-Werror", "/lab/guest/peripheral.c", "-linput", "-o", WORK / "peripheral")
    results = {}
    for rules in (False, True):
        if rules:
            for name in (
                "usr/share/libinput/99-omarchy-yingtian.quirks",
                "etc/udev/hwdb.d/61-evdev-xiaomi-stylus.hwdb",
            ):
                dest = Path("/") / name
                require(not dest.exists(), "Unexpected yingtian rules")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(DEVICE / name, dest)
            results["activation"] = activation()
        names = ("dhh", "combined") if rules else ("base", "boom")
        for label in names:
            results[label] = {"pad": {}, "pen": {}}
        for name, args in (
            ("single", (1,)),
            ("scroll", (2,)),
            ("second_palm", (2, 25, True)),
            ("high", (1, 15000)),
            ("other", (1,)),
        ):
            with pad("Test Touch" if name == "other" else "Xiaomi Touch") as device:
                command("udevadm", "settle")
                for preload, label in enumerate(names):
                    results[label]["pad"][name] = probe(device, preload, stroke, *args)
        for product, button, res in (
            (0xDEAD, False, 0),
            (0xDEAF, False, 0),
            (0xDEAB, False, 0),
            (0xDEAD, True, 0),
            (0xDEAD, False, 1212),
            (0xDEAD, True, 1212),
        ):
            key = f"{product:04x}" + ("_button" if button else "") + ("_scaled" if res else "")
            with pen(product, button, res) as device:
                command("udevadm", "settle")
                for preload, label in enumerate(names):
                    results[label]["pen"][key] = probe(device, preload, ink)
    return results
