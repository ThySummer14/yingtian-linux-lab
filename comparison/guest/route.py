"""Only use the pinned, non-interactive client configuration, inside the lab VM."""

import re
import shlex
import subprocess
from pathlib import Path

from clockcheck import guard, require

BOOM = Path("/lab/boom")
SESSION = BOOM / "o3-drm-session"


def session_prefix():
    # Pull settings from the non-interactive desktop launch, not from a generic login.
    script = SESSION.read_text()
    (line,) = re.findall(r'^VENV="([^"]+)"$', script, re.MULTILINE)
    require("AQ_NO_MODIFIERS=1 $VENV" in script and "$" not in line, "Unexpected desktop launch")
    return ["env", "AQ_NO_MODIFIERS=1", *shlex.split(line)]


def stable_link():
    guard(("shared", "resume"))
    old = Path("/usr/lib/libdisplay-info.so.3")
    # Execute only the pinned compatibility stanza inside the disposable guest.
    script = (BOOM / "build-rootfs-inner.sh").read_text()
    (block,) = re.findall(r"^if \[ -e /usr/lib/libdisplay-info.*?^fi$", script, re.MULTILINE | re.DOTALL)
    require(len(block.splitlines()) == 3, "Unexpected link block")
    subprocess.run(["bash", "-c", block], check=True)
    require(old.is_symlink() and old.resolve() == Path("/usr/lib/libdisplay-info.so.4").resolve(), "No guest link")
