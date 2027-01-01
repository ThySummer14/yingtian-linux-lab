"""Test BoomJY client variables in the existing systemd/Hyprland sleep harness."""

import json
from pathlib import Path

import desktop_baseline
import graphics
import launch
import presentation
import witness
from clockcheck import guard, require
from route import session_prefix, stable_link


def main():
    guard(("resume",))
    result_file = Path("/out/mobile.json")
    install = graphics.install_clients
    present = presentation.test_window
    prepare_windows = presentation.setup
    prefix = session_prefix()
    samples = {}

    def clients():
        install()
        if any((graphics.PACKAGES / "omarchy").glob("vulkan-virtio-android-*:26.3.1-1-*.zst")):
            stable_link()

    def start():
        prepare_windows()
        samples["launch"] = launch.run()

    def exercise(desk, label, **kwargs):
        require(label == "venus", "Unexpected baseline")
        # Only client-side settings change. The compositor and sleep hooks stay fixed.
        samples["local"] = present(desk, "direct")
        samples["default"] = present(desk, "default")
        return present(desk, "venus", **kwargs)

    graphics.install_clients = clients
    graphics.TARGET = prefix
    presentation.CPU_TARGET = [*prefix, "LIBGL_ALWAYS_SOFTWARE=1"]
    presentation.setup = start
    presentation.test_window = exercise
    first = witness.snapshot()
    desktop_baseline.main()
    samples["witness"] = witness.compare(first, witness.snapshot())
    samples["combined"] = json.loads(result_file.read_text())
    result_file.write_text(json.dumps(samples, indent=2) + "\n")


if __name__ == "__main__":
    main()
