"""Virtual evdev probes. Refuse to run outside the isolated, diskless QEMU lab."""
import os
from pathlib import Path
import subprocess

from evdev import AbsInfo, UInput, ecodes as ev


def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True, timeout=35).stdout


def check_guest():
    if not (os.getuid() == 0 and Path("/lab/guest/init").is_file()
            and "yingtian_lab=1" in Path("/proc/cmdline").read_text().split()
            and Path("/sys/block/vda/serial").read_text().strip() == "lab-arch"
            and Path("/sys/block/vdb/serial").read_text().strip() == "lab-input"):
        raise SystemExit("This test only runs in the lab guest")


def create(product, kind, bus=0, index=0):
    def axis(code, limit):
        return code, AbsInfo(0, 0, limit, 0, 0, 0)
    if kind == "touch":
        axes = [axis(ev.ABS_MT_SLOT, 9), axis(ev.ABS_MT_TRACKING_ID, 65535),
                axis(ev.ABS_MT_POSITION_X, 227199), axis(ev.ABS_MT_POSITION_Y, 340799)]
        keys = [ev.BTN_TOUCH]
        name = "Xiaomi_Touch_Input_0"
    else:
        axes = [axis(ev.ABS_X, 227199), axis(ev.ABS_Y, 340799), axis(ev.ABS_PRESSURE, 8191)]
        keys = [ev.BTN_TOUCH, ev.BTN_TOOL_PEN, ev.BTN_STYLUS]
        name = f"Xiaomi_Touch_Stylus_Input_0_{index}"
    return UInput({ev.EV_ABS: axes, ev.EV_KEY: keys}, name=name, vendor=0x06C2,
                  product=product, bustype=bus, version=1, input_props=[ev.INPUT_PROP_DIRECT])
