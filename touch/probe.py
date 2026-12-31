"""Check access in a real unprivileged process without collecting any events."""
import fcntl
import json
import os
import runpy
import selectors
import sys
from pathlib import Path

import evdev

assert os.getuid() != 0 and Path("/lab/guest/init").is_file()
nodes = json.loads(sys.argv[1])
result = {}
for name, path in nodes.items():
    allowed = []
    for label, mode in (("read", os.O_RDONLY), ("write", os.O_WRONLY), ("both", os.O_RDWR)):
        try:
            fd = os.open(path, mode | os.O_NONBLOCK)
        except PermissionError:
            continue
        os.close(fd)
        allowed.append(label)
    result[name] = allowed
row = {"access": result, "default_list": nodes["panel"] in evdev.list_devices(),
       "read_list": nodes["panel"] in evdev.list_devices(writable=False)}
if Path("/usr/lib/loa/touch-gestures.py").is_file():
    gestures = runpy.run_path("/usr/lib/loa/touch-gestures.py")
    with selectors.DefaultSelector() as sel:
        trackers = {}
        gestures["sync_touch_devices"](sel, trackers)
        gestures["sync_touch_devices"](sel, trackers)
        row["trackers"] = [t.dev.path for t in trackers.values()]
        for fd in list(trackers):
            assert fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDONLY
            gestures["close_tracker"](sel, trackers, fd)
        assert not trackers
print(json.dumps(row))
