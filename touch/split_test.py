"""Start and stop the two children of the guest-only gesture channel."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
import time

from inputs import check_guest


def until(test, children):
    limit = time.monotonic() + 10
    while not test():
        if any(p.poll() is not None for p in children) or time.monotonic() > limit:
            raise RuntimeError("Gesture process did not reach its marker")
        time.sleep(.03)


@contextmanager
def channel(env, desktop):
    check_guest()
    runtime = Path(env["XDG_RUNTIME_DIR"])
    until((runtime / "split-request").exists, [desktop])
    with process_pair(env, desktop, Path("/out")):
        (runtime / "split-ready").touch()
        yield


@contextmanager
def process_pair(env, desktop, logs, contacts=None, watch=subprocess.DEVNULL, automatic=False):
    check_guest()
    runtime = Path(env["XDG_RUNTIME_DIR"])
    reader_log, session_log = logs / "reader.log", logs / "dispatch.log"
    isolated = {"PATH": "/usr/bin", "LANG": "C.UTF-8", "SCREEN_NODE": env["SCREEN_NODE"]}
    if contacts is not None:
        isolated["CONTACTS"] = contacts
    user = env["USER"]
    if user not in {"nobody", "observer"}:
        raise ValueError("Unknown test identity")
    program = ["--no-new-privs", "python3", "-I", "/lab/guest/channel.py"]
    children = []
    try:
        with reader_log.open("w") as err, session_log.open("w") as log:
            reader = subprocess.Popen(
                ["setpriv", "--reuid=labreader", "--regid=labreader", "--init-groups", *program, "read"],
                cwd="/", env=isolated, stdin=watch, stdout=subprocess.PIPE, stderr=err)
            children.append(reader)
            session = subprocess.Popen(
                ["setpriv", "--reuid=" + user, "--regid=" + user, "--groups=render,video", *program, "dispatch"],
                cwd="/", env=dict(isolated, XDG_RUNTIME_DIR=str(runtime)), stdin=reader.stdout,
                stdout=log, stderr=subprocess.STDOUT)
            children.append(session)
            reader.stdout.close()
            until(lambda: "reader-ready" in reader_log.read_text()
                  and "dispatcher-ready" in session_log.read_text(), [*children, desktop])
            yield reader, session
            if not automatic:
                if any(child.poll() is not None for child in children):
                    raise RuntimeError("Gesture process exited before the end of the swipes")
                reader.terminate()
            if reader.wait(timeout=4) or session.wait(timeout=4):
                raise RuntimeError("Channel shutdown failed")
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=5)
