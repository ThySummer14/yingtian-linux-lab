"""Isolate the default Wayland failure from suspend and the healthy desktop."""
import json
from pathlib import Path

from clockcheck import guard, require
import graphics
import presentation
from session_trial import desktop


def exercise(env, *_):
    guard(("resume",))
    graphics.setup(Path(env["OMARCHY_PATH"]))
    patched = (graphics.PACKAGES / "omarchy").is_dir()
    if patched:
        graphics.install_clients()
    presentation.setup()
    result = dict(desktops=[])
    with graphics.service() as server, desktop(env, "nobody", result, {}) as desk:
        result["vulkan"] = graphics.vulkan({}, graphics.TARGET) if patched else graphics.vulkan(graphics.VTEST)
        result["software_before"] = presentation.test_window(desk, "venus")
        result["default"] = presentation.test_window(desk, "default")
        result["software_after"] = presentation.test_window(desk, "venus")
        require(server.poll() is None, "Software server lost after client disconnect")
    Path("/out/mobile.json").write_text(json.dumps(result, indent=2) + "\n")
