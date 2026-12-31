"""Feed synthetic input to a private ARM Linux guest. Never run on the host."""
from contextlib import ExitStack, nullcontext
import grp
import json
import os
from pathlib import Path
import stat
import subprocess
import time
from inputs import check_guest, create, ev, run, UInput, AbsInfo

check_guest()
plugin = os.environ["PHASE"] in ("plugin", "unbound")
phase = os.environ["PHASE"]
isolated = phase in ("isolated", "session", "resume")
live = phase in ("liveold", "livenew")
patched = isolated or live or phase in ("devices", "refresh")
out = Path("/out")
records = {}
touch_name = "Xiaomi_Touch_Input_0"


def fixture(stack):
    def enter(dev):
        return stack.enter_context(dev)
    def similar(name, caps, vendor=0x06c2):
        return enter(UInput(caps, name=name, vendor=vendor, product=0x0050,
                            bustype=0, version=1, input_props=[ev.INPUT_PROP_DIRECT]))
    keypad = {ev.EV_KEY: list(range(1, 64))}
    xy = {ev.EV_ABS: [(n, AbsInfo(0, 0, 12000, 0, 0, 0))
                      for n in (ev.ABS_MT_POSITION_X, ev.ABS_MT_POSITION_Y)],
          ev.EV_KEY: [ev.BTN_TOUCH]}
    cases = {
        "panel": enter(create(0x0050, "touch")),
        "near-product": enter(create(0x0051, "touch")),
        "same-id-usb": enter(create(0x0050, "touch", bus=3)),
        "wrong-name": similar("Another tablet", xy),
        "wrong-vendor": similar(touch_name, xy, 0x06c3),
        "keyboard": similar(touch_name, keypad),
        "hybrid": similar(touch_name, {**xy, ev.EV_KEY: [ev.BTN_TOUCH] + keypad[ev.EV_KEY]}),
        "combined-pen": similar(touch_name, {
            ev.EV_ABS: xy[ev.EV_ABS] + [(n, AbsInfo(0, 0, 12000, 0, 0, 0))
                                       for n in (ev.ABS_X, ev.ABS_Y, ev.ABS_PRESSURE)],
            ev.EV_KEY: [ev.BTN_TOUCH, ev.BTN_TOOL_PEN, ev.BTN_STYLUS]}),
    }
    for i, product in enumerate((0xdead, 0xdeaf, 0xdeab)):
        cases["pen-%04x" % product] = enter(create(product, "pen", index=i))
    run("udevadm", "settle", "--timeout=10")
    return cases


def inspect(tag, devices):
    paths = {name: dev.device.path for name, dev in devices.items()}
    info = {}
    for name, path in paths.items():
        s = Path(path).stat()
        props = dict(x.split("=", 1) for x in run("udevadm", "info", "-q", "property",
                     "-n", path).splitlines() if "=" in x)
        info[name] = dict(node=path, group=grp.getgrgid(s.st_gid).gr_name,
                          uid=s.st_uid, mode=oct(stat.S_IMODE(s.st_mode)),
                          keyboard=props.get("ID_INPUT_KEYBOARD"),
                          tablet=props.get("ID_INPUT_TABLET"),
                          touchscreen=props.get("ID_INPUT_TOUCHSCREEN"),
                          alias=Path("/sys/class/input", Path(path).name,
                                     "device/modalias").read_text().strip())
    print(tag, info["panel"], flush=True)
    expected = patched and tag != "before" and not (phase == "liveold" and tag == "registered")
    rows = {}
    records[tag] = {"nodes": info, "users": rows}
    roles = ["control"] if tag == "before" else ["control", "existing", "prior-groups" if live else "provisioned"]
    if isolated and tag != "before":
        roles = ["control", "existing", "reader"]
    for user in roles:
        args = {"control": ["--reuid=observer", "--regid=observer", "--init-groups"],
                "prior-groups": ["--reuid=nobody", "--regid=nobody", "--groups=render,video"],
                "reader": ["--reuid=labreader", "--regid=labreader", "--init-groups"],
                "existing": ["--reuid=nobody", "--regid=nobody", "--init-groups"],
                "provisioned": ["--reuid=futureowner", "--regid=futureowner", "--init-groups"]}[user]
        result = subprocess.run(["setpriv", *args, "--no-new-privs", "python3",
                                 "/lab/guest/probe.py", json.dumps(paths)], text=True,
                                stdout=subprocess.PIPE, timeout=20, check=True)
        r = rows[user] = json.loads(result.stdout)
        allow = expected and (user == "reader" if isolated else user in ("existing", "provisioned"))
        if live and user in ("existing", "prior-groups"):
            summary = json.loads(run("setpriv", *args, "--no-new-privs", "python3",
                                     "/lab/guest/session_check.py", "--local"))
            r["metadata"] = summary
            print(user, "metadata", summary, flush=True)
        print(user, "accessible", {k:v for k,v in r["access"].items() if v},
              "tracked", r.get("trackers"), flush=True)
        (out / "access.json").write_text(json.dumps(records, indent=2) + "\n")
        assert not r["default_list"] and r["read_list"] == allow, r
        assert r["access"] == {k: ["read"] if allow and k == "panel" else [] for k in paths}, r
        assert r.get("trackers", []) == ([paths["panel"]] if allow else []), r
    for name, row in info.items():
        assert row["uid"] == 0
        if expected and name == "panel":
            assert (row["group"], row["mode"]) == ("omarchy-touch", "0o640"), row
        else:
            assert (row["group"], row["mode"]) == ("input", "0o660"), row


def press(touch, count):
    touch.write(ev.EV_KEY, ev.BTN_TOUCH, 1)
    for i in range(count):
        for code, value in ((ev.ABS_MT_SLOT, i), (ev.ABS_MT_TRACKING_ID, 80+i),
                            (ev.ABS_MT_POSITION_X, 55000 + 31000*i),
                            (ev.ABS_MT_POSITION_Y, 175000)):
            touch.write(ev.EV_ABS, code, value)
    touch.syn()
    time.sleep(.12)


def slide_and_lift(touch, count, step, orientation=0):
    for frame in range(1, 6):
        for i in range(count):
            touch.write(ev.EV_ABS, ev.ABS_MT_SLOT, i)
            delta = step * frame * 8000 * (1 if orientation in (0, 1) else -1)
            if orientation in (0, 2):
                touch.write(ev.EV_ABS, ev.ABS_MT_POSITION_Y, 175000 + delta)
            else:
                touch.write(ev.EV_ABS, ev.ABS_MT_POSITION_X, 55000 + 31000*i + delta)
        touch.syn()
        time.sleep(.028)
    touch.write(ev.EV_KEY, ev.BTN_TOUCH, 0)
    for i in range(count):
        touch.write(ev.EV_ABS, ev.ABS_MT_SLOT, i)
        touch.write(ev.EV_ABS, ev.ABS_MT_TRACKING_ID, -1)
    touch.syn()
    time.sleep(.45)


def swipe(touch, count, step, orientation=0):
    press(touch, count)
    slide_and_lift(touch, count, step, orientation)


if not plugin:
    run("useradd", "-M", "-U", "-G", "render,video", "observer")
    if live or isolated:
        run("usermod", "-aG", "render,video", "nobody")
    with ExitStack() as stack:
        initial = fixture(stack)
        inspect("before", initial)
        subprocess.run(["bash", "/lab/guest/install.sh"], check=True, timeout=95)
        run("udevadm", "settle", "--timeout=10")
        if live:
            inspect("registered", initial)
            # A separate positive control for the same node, after the first observation.
            panel = Path(initial["panel"].device.path).name
            run("udevadm", "trigger", "--action=change", "--subsystem-match=input",
                "--sysname-match=" + panel, "--settle")
        inspect("after-change", initial)
    run("udevadm", "settle", "--timeout=10")
    with ExitStack() as stack:
        newly = fixture(stack)
        inspect("hotplug", newly)
        print("Access checks OK")
    run("udevadm", "settle", "--timeout=10")
if live:
    raise SystemExit(0)
with create(0x0050, "touch") as screen:
    run("udevadm", "settle", "--timeout=10")
    seat_args = ["-g", "seat"] if isolated else ["-u", "nobody"]
    seat = subprocess.Popen(["seatd", *seat_args], env=dict(os.environ, SEATD_VTBOUND="0"),
                            stdout=(out/"seat.log").open("w"), stderr=subprocess.STDOUT)
    try:
        runtime = Path(os.environ["XDG_RUNTIME_DIR"])
        env = dict(os.environ, SCREEN_NODE=screen.device.path)
        if phase in ("session", "resume"):
            if phase == "resume":
                from resume import exercise
            else:
                from session_trial import exercise
            exercise(env, screen, press, slide_and_lift, swipe)
            raise SystemExit(0)
        groups = "render,video,omarchy-touch" if patched else "render,video"
        if isolated:
            from split_test import channel
            groups = "render,video,seat"
        with subprocess.Popen(["setpriv", "--reuid=65534", "--regid=65534", "--groups=" + groups,
                               "--no-new-privs", "dbus-run-session", "--", "bash",
                               "/lab/guest/desktop.sh"], env=env) as desktop:
            tasks = [("single",1,-1,0), ("pair",2,-1,0), ("move",4,-1,0), ("switch",3,1,0)]
            state = Path("/run/loa-autorotate/state.json")
            if patched or os.environ["PHASE"] == "plugin":
                state.parent.mkdir(exist_ok=True)
                for t in range(4):
                    tasks.extend((f"t{t}-" + name, n, step, t) for name,n,step in
                                 (("three-left",3,-1), ("four-right",4,1),
                                  ("four-left",4,-1), ("three-right",3,1)))
            def send(label, count, step, t):
                start = time.monotonic()
                while not (runtime / label).exists():
                    if desktop.poll() is not None:
                        raise RuntimeError("desktop stopped before " + label)
                    if time.monotonic() - start > 30:
                        desktop.terminate()
                        raise RuntimeError("timeout before " + label)
                    time.sleep(.025)
                if label.startswith("t") or label == "stopped":
                    state.write_text(json.dumps({"display_transform": t}))
                swipe(screen, count, step, t)
                (runtime / (label + ".done")).touch()
            scope = channel(env, desktop) if isolated else nullcontext()
            with scope:
                for task in tasks:
                    send(*task)
            if isolated:
                send("stopped", 3, -1, 0)
            assert desktop.wait(timeout=30) == 0
    finally:
        seat.terminate()
        seat.wait(timeout=5)
