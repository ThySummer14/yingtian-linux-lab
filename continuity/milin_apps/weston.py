"""Reformat one window from our isolated Weston 14 lab. Do not use on a personal session."""

import re

PREFIX = re.compile(r"^\[[^]\r\n]+\]\[proto\] client ([0-9a-fx]+) \(PID (\d+)\) (ev|rq) (.*)")
WINDOW = re.compile(r"^xdg_surface@\d+\.get_toplevel\(new id xdg_toplevel@\d+\)$")
# Forward only the object operations used by the existing buffer classifier.
MESSAGES = re.compile(
    r"^(?:wl_display|xdg_surface|xdg_toplevel|xdg_wm_base|wl_buffer|wl_surface|"
    r"wl_shm_pool|wl_compositor|zwp_linux_buffer_params_v1)@\d+\."
    r"(?:get_registry|sync|delete_id|error|create_surface|get_xdg_surface|get_toplevel|"
    r"create_buffer|create_immed|create|created|failed|attach|commit|destroy)\("
)


def toplevel(lines):
    """One new Blender process, no overlapping apps. Numeric IDs are connection-local."""
    streams = {}
    windows = []
    for line in lines:
        match = PREFIX.match(line)
        if not match:
            continue
        client, pid, direction, payload = match.groups()
        key = client, pid
        stream = streams.setdefault(key, [])
        if not MESSAGES.match(payload):
            continue
        if direction == "rq" and WINDOW.fullmatch(payload):
            windows.append(key)
        if not re.fullmatch(r"[a-z0-9_@.(), +\-]+", payload):
            raise ValueError("Unexpected buffer message")
        # The client parser uses direction and order only. This dummy prefix
        # deliberately discards timestamps, process IDs and client addresses.
        arrow = "-> " if direction == "rq" else ""
        stream.append("[0.000] " + arrow + payload + "\n")
    if len(windows) != 1:
        raise ValueError("Expected one compositor window")
    window = windows[0]
    return sum(pid == window[1] for _, pid in streams), "".join(streams[window])
