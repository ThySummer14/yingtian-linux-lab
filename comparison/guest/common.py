"""Helpers for guest-only code. Never apply a device configuration to the host."""

import subprocess
from contextlib import contextmanager
from pathlib import Path

from clockcheck import guard

BOOM = Path("/lab/boom")
DHH = Path("/source/default/android")
LOCAL = Path("/usr/local/bin")


def command(*args, **kwargs):
    return subprocess.run(args, timeout=12, check=True, capture_output=True, text=True, **kwargs).stdout.strip()


def executable(path, source):
    guard(("shared",))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source)
    path.chmod(0o755)


@contextmanager
def daemon(out, *args, **kwargs):
    guard(("shared",))
    with out.open("w") as log, subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, **kwargs) as proc:
        try:
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            if proc.returncode:
                print(out.name, out.read_text()[-500:], flush=True)
