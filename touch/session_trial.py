"""Exercise two successive desktops and a real, self-owned lock in the VM only."""
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
import pwd
import select
import subprocess

from channel import require
from contacts import may_start
from inputs import check_guest, run
from split_test import process_pair, until

OUT = Path("/out")
RUNTIMES = {"nobody": "/run/lab", "observer": "/run/observer"}


def as_user(user, seat=False):
    groups = "render,video,seat" if seat else "render,video"
    return ["setpriv", "--reuid=" + user, "--regid=" + user, "--groups=" + groups, "--no-new-privs"]


def summary(path):
    return path.read_text().splitlines()


class Desktop:
    def __init__(self, env, process, evidence, history):
        self.env = env
        self.process = process
        self.evidence = evidence
        self.history = history
        self.user = env["USER"]
        self.pair = None
        self.watchers = {}
        self.unlocked = True
        self.logs = Path(env["XDG_RUNTIME_DIR"]) / "checks"
        until((self.logs / "ready").exists, [process])
        display, self.window = summary(self.logs / "desktop")
        instance, = json.loads((self.logs / "instances.json").read_text())
        self.env.update(WAYLAND_DISPLAY=display, HYPRLAND_INSTANCE_SIGNATURE=instance["instance"])

    def call(self, *args):
        return subprocess.run([*as_user(self.user), *args], env=self.env, cwd=self.env["HOME"],
                              text=True, capture_output=True, timeout=4)

    def query(self, name):
        command = self.call("hyprctl", "-j", name)
        command.check_returncode()
        return json.loads(command.stdout)

    def measure(self, label):
        running = [p.poll() is None for p in self.pair or ()]
        require(not any(running) or all(running), "Partial channel")
        # Inspect only this trial's reader processes in the synthetic guest.
        # A static workspace alone would not establish that reading stopped.
        panel = Path(self.env["SCREEN_NODE"])
        handles = 0
        for reader in self.history["reader"]:
            for fd in Path(f"/proc/{reader}/fd").glob("*"):
                if fd.readlink() == panel:
                    handles += 1
        require(handles == int(any(running)), "Unexpected number of open panel descriptors")
        probe = self.call(self.env["OMARCHY_PATH"] + "/bin/omarchy-hyprland-session-locked")
        monitors = self.query("monitors")
        current = self.query("activeworkspace")["id"]
        window, = [c for c in self.query("clients") if c["address"] == self.window]
        item = dict(step=label, user=self.user, probe=probe.returncode,
                    lock_flag=any("LOCK" in m.get("solitaryBlockedBy", []) for m in monitors),
                    reader=any(running), panel_fds=handles, focus=current, window=window["workspace"]["id"])
        print("measurement", item, flush=True)
        self.evidence["checks"].append(item)
        return may_start(probe.returncode, monitors)

    def missing_ipc(self):
        probe = self.call("env", "HYPRLAND_INSTANCE_SIGNATURE=no-such-lab-desktop",
                          self.env["OMARCHY_PATH"] + "/bin/omarchy-hyprland-session-locked")
        admitted = may_start(probe.returncode, self.query("monitors"))
        require(not admitted, "Unconfirmed probe admitted")
        self.evidence["missing_ipc"] = dict(probe=probe.returncode, admitted=admitted)

    def expect(self, label, event):
        process = self.watchers[label]
        ready, _, _ = select.select([process.stdout], [], [], 4)
        require(ready, f"Notification timeout for {label} at {event}")
        code = process.stdout.read(1)
        require(code == event, f"{label} expected {event}, got {code}, status {process.poll()}")
        name = {b"S": "subscribed", b"L": "locked", b"U": "unlocked", b"D": "display-closed"}[code]
        self.evidence["observers"][label].append(name)
        print("notification", label, name, flush=True)

    def end_observation(self, label):
        watcher = self.watchers[label]
        watcher.stdin.write(b"Q")
        require(watcher.wait(timeout=4) == 0, "Observer failed to exit")
        self.evidence["observers"][label].append("closed")

    def sign_out(self):
        (self.logs / "done").touch()
        require(self.process.wait(timeout=12) == 0, "Desktop shutdown error")
        if self.pair:
            # The compositor leaves first. Only the watch pipe can stop this pair.
            require(all(p.wait(timeout=4) == 0 for p in self.pair), "Still active after logout")
            for label, watcher in self.watchers.items():
                self.expect(label, b"D")
                require(watcher.wait(timeout=4) == 0, "Observer outlived desktop")

    @contextmanager
    def watch(self, label):
        require(self.pair is None, "Subscribe before reading contacts")
        with subprocess.Popen([*as_user(self.user), "/run/lock-fixture", "watch"],
                              env=self.env, cwd="/", bufsize=0,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as observer:
            self.evidence["observers"][label] = []
            self.watchers[label] = observer
            try:
                if not self.unlocked:
                    self.expect(label, b"L")
                self.expect(label, b"S")
                yield
                require(self.pair is None, "Channel left open when observer stopped")
                extra, _ = observer.communicate(b"Q" if observer.poll() is None else None, timeout=4)
                require(observer.returncode == 0 and not extra, "Unexpected lock notification")
            finally:
                del self.watchers[label]
                if observer.poll() is None:
                    observer.terminate()

    @contextmanager
    def gestures(self, name, mode="fresh", automatic=False):
        require(self.pair is None and self.process.poll() is None, "Desktop not ready")
        require(self.unlocked and self.watchers and all(p.poll() is None for p in self.watchers.values()),
                "Active lock observer required")
        require(self.measure(name + "-before"), "Unconfirmed unlocked desktop")
        logs = OUT / name
        logs.mkdir()
        watch = next(iter(self.watchers.values())).stdout
        with process_pair(self.env, self.process, logs, mode, watch, automatic) as pair:
            self.pair = pair
            reader, receiver = pair
            pipe = Path(f"/proc/{reader.pid}/fd/1").stat().st_ino
            require(pipe == Path(f"/proc/{receiver.pid}/fd/0").stat().st_ino, "Different pipes")
            for key, value in zip(("reader", "receiver", "pipe"), (reader.pid, receiver.pid, pipe)):
                require(value not in self.history[key], "Reused " + key)
                self.history[key].add(value)
            for child, user in ((reader, "labreader"), (receiver, self.user)):
                require(Path(f"/proc/{child.pid}").stat().st_uid == pwd.getpwnam(user).pw_uid,
                        "Unexpected process identity")
            yield
        self.pair = None
        require(all(not Path(f"/proc/{p.pid}").exists() for p in pair), "Process not reaped")
        record = dict(name=name, mode=mode, user=self.user, reader=summary(logs / "reader.log"),
                      dispatch=summary(logs / "dispatch.log"), exits=[p.returncode for p in pair])
        print("channel", record, flush=True)
        self.evidence["channels"].append(record)

    @contextmanager
    def lock(self, external=False):
        require((self.pair is not None) == external and self.user == "nobody", "Wrong lock path")
        self.unlocked = False
        with subprocess.Popen([*as_user(self.user), "/run/lock-fixture"], cwd="/", env=self.env,
                              text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as client:
            try:
                reply = client.stdout.readline().strip()
                require(reply == "locked+frame", f"Lock not ready ({reply}, status {client.poll()})")
                self.evidence["protocol"].append(reply)
                if external:
                    # No stop request. Do not consume the event until the reader
                    # wakes up, closes the panel and the dispatcher observes EOF.
                    require(all(p.wait(timeout=4) == 0 for p in self.pair), "No automatic stop")
                for label in self.watchers:
                    self.expect(label, b"L")
                prefix = "external-" if external else ""
                require(not self.measure(prefix + "locked"), "Reader admitted at the lock")
                yield
                require(not self.measure(prefix + "before-release"), "Unexpected start before unlock")
                text, _ = client.communicate("R", timeout=5)
                require(client.returncode == 0 and text.strip() == "release-roundtrip",
                        "Missing release confirmation")
                self.evidence["protocol"].append(text.strip())
                for label in self.watchers:
                    self.expect(label, b"U")
                self.unlocked = True
            finally:
                if client.poll() is None:
                    client.terminate()


@contextmanager
def desktop(base, user, results, history):
    home = "/home/lab" if user == "nobody" else "/home/observer"
    env = dict(base, USER=user, LOGNAME=user, HOME=home, OMARCHY_PATH=home + "/omarchy",
               XDG_RUNTIME_DIR=RUNTIMES[user])
    other, = [directory for identity, directory in RUNTIMES.items() if identity != user]
    with subprocess.Popen([*as_user(user, seat=True), "dbus-run-session", "--", "bash",
                           "/lab/guest/desktop.sh"], env=env, cwd=home) as process:
        try:
            desk = Desktop(env, process, results, history)
            require(desk.call("test", "!", "-x", other).returncode == 0, "Cross-user runtime")
            yield desk
            require(desk.pair is None, "Channel left running at sign-out")
            if not (desk.logs / "done").exists():
                desk.sign_out()
            version = json.loads((desk.logs / "version.json").read_text())
            results["desktops"].append(dict(user=user, runtime_isolated=True,
                hyprland=version["version"], hyprland_commit=version["commit"],
                config_errors=bool((desk.logs / "configerrors.txt").read_text().strip()),
                exit=int((desk.logs / "exit-status.txt").read_text())))
        finally:
            if process.poll() is None:
                process.terminate()


def exercise(env, screen, press, slide_and_lift, swipe):
    check_guest()
    require("phase=session" in Path("/proc/cmdline").read_text().split(), "Unexpected guest phase")
    run("install", "-d", "-o", "observer", "-g", "observer", "-m", "700",
        "/home/observer", RUNTIMES["observer"])
    run("cp", "-R", env["OMARCHY_PATH"], "/home/observer/omarchy")
    history = {key: set() for key in ("pipe", "reader", "receiver")}
    results = dict(protocol=[], observers={}, desktops=[], checks=[], channels=[])
    with desktop(env, "nobody", results, history) as a, ExitStack() as listeners:
        listeners.enter_context(a.watch("early"))
        a.missing_ipc()
        # Positive control on an unlocked test desktop. The initial three contacts
        # already exist when the unguarded tracker takes its kernel snapshot.
        press(screen, 3)
        with a.gestures("control", "control"):
            slide_and_lift(screen, 3, -1)
            a.measure("continued-control")
            swipe(screen, 3, 1)
            a.measure("return-control")
        press(screen, 3)
        with a.gestures("guard"):
            slide_and_lift(screen, 3, -1)
            a.measure("continued-guard")
            swipe(screen, 4, -1)
            a.measure("fresh-move")
        with a.lock():
            listeners.enter_context(a.watch("during-lock"))
            swipe(screen, 3, -1)
            a.measure("locked-three")
            swipe(screen, 4, 1)
            a.measure("locked-four")
            press(screen, 3)
        with a.gestures("resume"):
            slide_and_lift(screen, 3, -1)
            a.measure("continued-unlock")
            swipe(screen, 3, 1)
            a.measure("fresh-switch")
        with ExitStack() as other_lock:
            with a.gestures("notify", automatic=True):
                swipe(screen, 3, -1)
                a.measure("before-external-lock")
                other_lock.enter_context(a.lock(external=True))
            swipe(screen, 4, 1)
            a.measure("external-swipe")
        with a.gestures("signout"):
            press(screen, 4)
    # A's compositor, reader and dispatcher must all be gone before B starts.
    with desktop(env, "observer", results, history) as b:
        with b.watch("second"), b.gestures("handoff", automatic=True):
            slide_and_lift(screen, 4, -1)
            b.measure("continued-handoff")
            swipe(screen, 4, -1)
            b.measure("fresh-second")
            swipe(screen, 4, 1)
            b.measure("return-second")
            b.end_observation("second")
        swipe(screen, 3, -1)
        b.measure("no-reader")
        with b.watch("reconnected"), b.gestures("clear", automatic=True):
            swipe(screen, 3, -1)
            b.measure("clean-start")
            swipe(screen, 3, 1)
            b.measure("clean-return")
            b.sign_out()
    results["distinct"] = {key: len(items) for key, items in history.items()}
    (OUT / "session.json").write_text(json.dumps(results, indent=2) + "\n")
