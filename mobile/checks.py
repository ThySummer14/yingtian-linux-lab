"""Strict, offline expectations for this pinned, deliberately CPU-only lab."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "vm/inputs.lock.json").read_text())
REFRESH = json.loads((ROOT / "third_party/omarchy/refresh.json").read_text())
CPU = "llvmpipe (LLVM 23.1.7, 128 bits)"
VENUS = f"Virtio-GPU Venus ({CPU})"
ZINK = f"zink Vulkan 1.4({VENUS} (MESA_LLVMPIPE))"
CPU_DEVICE = dict(deviceType="PHYSICAL_DEVICE_TYPE_CPU", deviceName=CPU, driverName="llvmpipe")
REMOTE_DEVICE = dict(deviceType="PHYSICAL_DEVICE_TYPE_CPU", deviceName=VENUS, driverName="venus")
FRAMES = [[n, 6144, 0] for n in range(3)]
AWAKE = dict(continued=True, suspend_delta=0)
DESKTOP = dict(user="nobody", runtime_isolated=True, hyprland="0.57.2",
               hyprland_commit="11cbc6c577b84ffb1edf4df3fc5b6128c3ae6947", config_errors=False, exit=0)
ARCH_GL = "OpenGL ES 3.2 Mesa 26.3.3-arch1.1"
OMARCHY_GL = "OpenGL ES 3.2 Mesa 26.3.1"
SOFTWARE = dict(swaps=[0, 1], visible=[True, True], renderer=ZINK, version=OMARCHY_GL,
                exit=0, attach_error=False, blob_error=False)


def verify_output(path, log):
    # A poweroff race can leave a disk error *after* the guest's success line.
    if "I/O error, dev vd" in log:
        raise ValueError("Guest virtual disk error")
    receipts = re.findall(r"^LAB_OUTPUT (\d+) ([a-f0-9]{64})\r?$", log, re.MULTILINE)
    if len(receipts) != 1:
        raise ValueError("Missing or ambiguous output checksum")
    size, digest = receipts[0]
    if not 0 < int(size) <= min(path.stat().st_size, 16 * 1024 * 1024):
        raise ValueError("Invalid guest archive size")
    with path.open("rb") as stream:
        data = stream.read(int(size))
        if len(data) != int(size) or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Guest archive checksum mismatch")
    return data


def equal(path, value, wanted):
    if type(value) is not type(wanted):
        raise AssertionError(f"{path} expected {type(wanted).__name__}, got {type(value).__name__}")
    if isinstance(wanted, dict):
        if value.keys() != wanted.keys():
            raise AssertionError(f"{path} unexpected or missing fields {value.keys() ^ wanted.keys()}")
        for key in wanted:
            equal(f"{path}.{key}", value[key], wanted[key])
    elif isinstance(wanted, list):
        if len(value) != len(wanted):
            raise AssertionError(f"{path} expected {len(wanted)} entries, got {len(value)}")
        for n, item in enumerate(wanted):
            equal(f"{path}[{n}]", value[n], item)
    elif value != wanted:
        raise AssertionError(f"{path} expected {wanted!r}, got {value!r}")


def gl(renderer, omarchy=False):
    return dict(frames=FRAMES, renderer=renderer, version=OMARCHY_GL if omarchy else ARCH_GL)


def gpu(shared):
    refused = dict(exit=2, rendered=False, failed_init=True, no_physical_device=True)
    row = {
        "android_server_interpreter": "/system/bin/bootstrap/linker64",
        "udmabuf": shared,
        "export": {"desktop": "allocation refused", "server": "exported" if shared else "allocation refused"},
        "local": CPU_DEVICE, "linux_venus": REMOTE_DEVICE, "omarchy_venus": REMOTE_DEVICE,
        "llvmpipe": gl(CPU), "zink_local": gl(f"zink Vulkan 1.4({CPU} (MESA_LLVMPIPE))"),
        "default_launcher": refused,
    }
    if shared:
        row.update(zink_linux_venus=gl(ZINK), zink_omarchy_venus=gl(ZINK, True),
                   no_server=refused, reconnected=gl(ZINK, True))
    return row


def sleep(seconds):
    return dict(state="s2idle", alarm_seconds=seconds, success=1, failures=0,
                rtc_interrupt=1, rtc_woke_guest=True, heartbeat_paused=True, heartbeat_resumed=True)


def power():
    expected = {
        "systemd": "263", "can_suspend": "yes", "awake": AWAKE,
        "lid_policy": {"HandleLidSwitch": "suspend", "HandleLidSwitchExternalPower": "suspend",
                       "HandleLidSwitchDocked": "ignore"},
        "signals": ["true", "false"] * 3, "cycles": {},
    }
    steps = ["pre suspend 1 Off 0", "post suspend 1 Off 0"]
    for name, level in (("mid", 2048), ("max", 4095), ("absent", 1234)):
        expected["cycles"][name] = dict(
            sleep(5), service="success", delay_reacquired=True, display=["Off", "On"],
            radio=steps, panel=steps, frozen=["1", "1"], wifi=["disconnect"], profile=["apply", "apply"],
            touch=[] if name == "absent" else ["tp-suspend-en", "tp-suspend-off"],
            timeout=name == "absent", saved=level, restored=level, snapshot_removed=True)
    ready = dict(calls=[{"exit": 0}], touch=["tp-suspend-off"])
    expected["missing_input"] = dict(waited=True, input_present=False, touch=["tp-suspend-off"],
                                     exit=0, warning=False)
    expected["watcher"] = {
        "failed": dict(writes=[], calls=[], touch=[]),
        "dark": dict(writes=[], **ready),
        "mid": dict(writes=[2049, 2048], **ready),
        "max": dict(writes=[4094, 4095], **ready),
        "late": dict(writes=[2049, 2048], calls=[{"timeout": 5}], still_waiting=True,
                     post_exit=0, post_touch=["tp-suspend-off"], delay_ms=6500),
    }
    return expected


def resume():
    account = "nobody"
    display = dict(direct=dict(swaps=[0, 1], visible=[True, True], renderer=CPU, version=OMARCHY_GL, exit=0),
                   venus=SOFTWARE)
    wake = dict(sleep(4), dpms=["off", "on"])
    result = {
        "protocol": ["locked+frame", "release-roundtrip"] * 2,
        "observers": {"resume": ["subscribed", "locked", "unlocked", "locked", "unlocked"]},
        "desktops": [DESKTOP],
        "awake": AWAKE, "cycles": [wake, wake], "vulkan": REMOTE_DEVICE,
        "before": display, "presentation": display,
        "copied": [dict(frame=i, visible=True, exit=0) for i in range(3)],
        "graphics": gl(ZINK, True), "channels": [], "checks": [],
        "distinct": {"pipe": 3, "reader": 3, "receiver": 3},
    }
    for name, actions in (("initial", "3"), ("held", "214"), ("no-contacts", "34")):
        reader = ["waiting", "reader-ready", "released"] if name == "held" else ["clear", "reader-ready"]
        result["channels"].append(dict(name=name, mode="fresh", user=account, reader=reader,
                                       dispatch=["account=nobody", "dispatcher-ready", *actions, "eof"],
                                       exits=[0, 0]))

    def sample(step, focus, window, reader=False, locked=False):
        result["checks"].append(dict(step=step, user=account, focus=focus, window=window,
                                     lock_flag=locked, probe=0 if locked else 1, reader=reader,
                                     panel_fds=int(reader)))
    sample("initial-before", 1, 1)
    sample("initial-move", 2, 2, True)
    for step in ("locked", "wake-held", "before-release"):
        sample(step, 2, 2, locked=True)
    sample("held-before", 2, 2)
    sample("ignore-old-swipe", 2, 2, True)
    sample("first-fresh-switch", 1, 2, True)
    sample("focus-return", 2, 2, True)
    sample("window-return", 1, 1, True)
    for step in ("locked", "wake-locked-swipe", "before-release"):
        sample(step, 1, 1, locked=True)
    sample("no-contacts-before", 1, 1)
    sample("first-fresh-move", 2, 2, True)
    sample("final-return", 1, 1, True)
    return result


def combined():
    expected = power()
    del expected["watcher"]
    del expected["missing_input"]
    del expected["cycles"]["absent"]
    expected["signals"] = ["true", "false"] * 2
    locked = dict(user="nobody", focus=1, window=1, lock_flag=True, probe=0, reader=False, panel_fds=0)
    expected.update(
        desktops=[DESKTOP], vulkan=REMOTE_DEVICE, connector="Virtual-1", panel_readable=False,
        protocol=["locked+frame", "release-roundtrip"] * 2,
        observers={"combined": ["subscribed", "locked", "unlocked", "locked", "unlocked"]},
        checks=[dict(locked, step=step) for step in ("locked", "before-release")] * 2,
        window=dict(SOFTWARE, swaps=[0, 1, 2], visible=[True] * 3, taps=[["down", "up"]] * 3))
    return expected


def check_mobile(report, project, *, gpu_no_reset=True):
    expected = {"project": project, "base": CONFIG["omarchy"]["commit"], "target": "aarch64 virt"}
    if project in ("resume", "combined", "wsi"):
        expected.update(candidate=CONFIG["candidate"]["commit"], refresh=REFRESH["commit"],
                        gpu_no_reset=gpu_no_reset)
    if project == "graphics":
        expected["phases"] = {"plain": gpu(False), "shared": gpu(True)}
        expected["configuration_delta"] = ["# CONFIG_UDMABUF is not set", "CONFIG_UDMABUF=y"]
    elif project in ("power", "resume", "combined"):
        expected["phases"] = {project: {"power": power, "resume": resume, "combined": combined}[project]()}
    elif project == "wsi":
        expected["phases"] = {}
        for case, version in (("arch", ARCH_GL), ("omarchy", OMARCHY_GL)):
            normal = dict(SOFTWARE, version=version)
            failure = dict(swaps=[0], visible=[False], renderer=ZINK, version=version,
                           exit=-6, attach_error=True, blob_error=True)
            if case == "arch":
                failure.update(shutdown_timeout=True, exit=-9)
            expected["phases"][case] = dict(desktops=[DESKTOP], vulkan=REMOTE_DEVICE, default=failure,
                                              software_before=normal, software_after=normal)
    else:
        raise ValueError(project)
    equal(project, report, expected)
