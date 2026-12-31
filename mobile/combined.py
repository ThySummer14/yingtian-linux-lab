"""Hold one visible Venus window across real logind transitions and locks."""
import json
import os
from pathlib import Path

from clockcheck import guard, require, until
import graphics
from inputs import check_guest, create
import presentation
from session_trial import desktop
import sleep_trial


def main():
    check_guest()
    guard(("resume",))
    result = sleep_trial.initial()
    result.update(desktops=[], observers={}, protocol=[], checks=[], cycles={})
    require("/user.slice/lab-ui.scope" in Path("/proc/self/cgroup").read_text(),
            "Desktop must be in the actual user slice")
    connector = Path("/sys/class/drm/card0-Virtual-1/dpms")
    require(connector.samefile(sleep_trial.FIX / "dpms"), "Expected the DRM connector")
    until(lambda: Path("/run/seatd.sock").is_socket())
    graphics.setup(Path("/source"))
    graphics.install_clients()
    presentation.setup()
    history = {"reader": set()}
    with sleep_trial.signals(result), create(0x0050, "touch") as panel, graphics.service():
        result["vulkan"] = graphics.vulkan({}, graphics.TARGET)
        env = dict(os.environ, SCREEN_NODE=panel.device.path)
        require(Path(panel.device.path).is_char_device(), "Missing input node")
        probe = graphics.execute(["test", "-r", panel.device.path], {}, strict=False)
        require(probe.returncode in (0, 1), "Input access check failed")
        result["panel_readable"] = probe.returncode == 0
        with desktop(env, "nobody", result, history) as desk, desk.watch("combined"):
            monitor, = desk.query("monitors")
            result["connector"] = monitor["name"]
            require(monitor["dpmsStatus"] and sleep_trial.lines("dpms") == ["On"], "Display off")

            def between(i):
                case, level = ("mid", 2048) if i == 1 else ("max", 4095)
                with desk.lock():
                    result["cycles"][case] = sleep_trial.cycle(case, level)
                    require(desk.query("monitors")[0]["dpmsStatus"], "Display not resumed")

            result["window"] = presentation.test_window(desk, "venus", between=between, panel=panel)
    Path("/out/mobile.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
