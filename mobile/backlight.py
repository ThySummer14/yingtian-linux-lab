"""Play synthetic panel events through the pinned watcher in the power VM."""
from contextlib import contextmanager
import importlib.util
from io import StringIO
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

from clockcheck import guard, require

FIX = Path("/run/model")
HOOK = Path("/source/default/android/xiaomi-yingtian/usr/lib/loa/backlight-watch.py")
WAKE = b"power change from (Off) to (On) : success"


def watcher():
    guard(("power",))
    spec = importlib.util.spec_from_file_location("lab_watcher", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require(module.THP_WAKE == "/usr/lib/loa/thp-wake.sh", "Unexpected wake command")
    return module


def event(module, data, value):
    # Replace only this module's IO. One synthetic kernel message per read.
    writes, calls = [], []
    queue = iter([data])
    module.os = SimpleNamespace(
        O_RDONLY=os.O_RDONLY, SEEK_END=os.SEEK_END, open=lambda path, mode: 1,
        lseek=lambda *args: 0, read=lambda fd, length: next(queue),
        access=os.access, X_OK=os.X_OK,
    )

    @contextmanager
    def panel(path, mode="r"):
        require(path in (module.BL_PATH, module.MAX_PATH), "Unexpected panel file")
        if mode == "r":
            yield StringIO(str(value if path == module.BL_PATH else 4095))
        else:
            require(path == module.BL_PATH and mode == "w", "Unexpected panel write")
            out = StringIO()
            yield out
            writes.append(int(out.getvalue()))

    def invoke(command, **kwargs):
        require(command == [module.THP_WAKE], "Unexpected subprocess")
        try:
            result = subprocess.run(command, **kwargs)
        except subprocess.TimeoutExpired as exc:
            calls.append({"timeout": exc.timeout})
            raise
        calls.append({"exit": result.returncode})
        return result

    module.open = panel
    module.subprocess = SimpleNamespace(run=invoke, SubprocessError=subprocess.SubprocessError)
    try:
        module.main()
    except StopIteration:
        pass
    else:
        raise RuntimeError("Watcher did not consume the event")
    return {"writes": writes, "calls": calls}


def replay():
    module = watcher()
    switch = FIX / "switch_state"
    require(not switch.exists(), "Expected the preceding missing controller case")
    trials = {}
    for name, message, value in [("failed", WAKE.replace(b"success", b"failed"), 2048),
                                 ("dark", WAKE, 0), ("mid", WAKE, 2048), ("max", WAKE, 4095)]:
        switch.write_text("")
        row = event(module, message, value)
        row["touch"] = switch.read_text().splitlines()
        trials[name] = row

    # Both paths start while the same control is missing. The watcher waits
    # up to five seconds. The post hook can keep waiting for about ten.
    switch.rename(FIX / "late")
    start = time.monotonic()
    with subprocess.Popen(["/usr/lib/loa/thp-sleep.sh", "post"]) as direct:
        try:
            row = event(module, WAKE, 2048)
            row["still_waiting"] = direct.poll() is None
            require(not switch.exists() and time.monotonic() - start < 6.5, "Missed the late fixture")
            time.sleep(max(0, 6.5 - (time.monotonic() - start)))
            switch.write_text("")
            row["post_exit"] = direct.wait(timeout=4)
            row["post_touch"] = switch.read_text().splitlines()
            row["delay_ms"] = 6500
            trials["late"] = row
        finally:
            if direct.poll() is None:
                direct.terminate()
    print("Panel playback", trials, flush=True)
    return trials


def missing_input():
    """Test the inverse failure after removing the synthetic input device."""
    guard(("power",))

    def registered():
        return any(p.read_text().strip() == "Xiaomi_Touch_Input_0"
                   for p in Path("/sys/class/input").glob("input*/name"))

    switch = FIX / "switch_state"
    require(switch.is_file() and not registered(), "Unexpected touch fixture")
    switch.write_text("")
    start = time.monotonic()
    command = subprocess.run(["/usr/lib/loa/thp-wake.sh"], capture_output=True, text=True, timeout=15)
    return dict(waited=time.monotonic() - start >= 9, input_present=registered(),
                touch=switch.read_text().splitlines(), exit=command.returncode,
                warning=bool(command.stderr.strip()))
