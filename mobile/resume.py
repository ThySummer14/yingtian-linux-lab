"""Keep a live GL context and a real compositor across two RTC wake-ups."""
import json
from pathlib import Path

from clockcheck import awake_control, guard, require, suspend, until
import graphics
import presentation
from session_trial import desktop


def display(desk, on):
    action = "on" if on else "off"
    cmd = desk.call("hyprctl", "dispatch", f'hl.dsp.dpms({{ action = "{action}" }})')
    cmd.check_returncode()
    until(lambda: [m["dpmsStatus"] for m in desk.query("monitors")] == [on])
    print("Display", action, flush=True)
    return action


def cycle(desk):
    off = display(desk, False)
    sample = suspend()
    sample["dpms"] = [off, display(desk, True)]
    return sample


def exercise(env, screen, press, slide_and_lift, swipe):
    guard(("resume",))
    graphics.setup(Path(env["OMARCHY_PATH"]))
    graphics.install_clients()
    presentation.setup()
    history = {key: set() for key in ("pipe", "reader", "receiver")}
    result = dict(protocol=[], observers={}, desktops=[], checks=[], channels=[],
                  cycles=[], awake=awake_control())
    with graphics.service() as server, graphics.continued_client() as (image, advance):
        result["vulkan"] = graphics.vulkan({}, graphics.TARGET)
        with desktop(env, "nobody", result, history) as desk:
            result["before"] = presentation.compare(desk)
            result["copied"] = [presentation.test_window(desk, "copy", image)]
            with desk.watch("resume"):
                with desk.gestures("initial"):
                    swipe(screen, 4, -1)
                    desk.measure("initial-move")
                with desk.lock():
                    press(screen, 3)
                    result["cycles"].append(cycle(desk))
                    desk.measure("wake-held")
                _, image = advance()
                result["copied"].append(presentation.test_window(desk, "copy", image, 1))
                with desk.gestures("held"):
                    slide_and_lift(screen, 3, -1)
                    desk.measure("ignore-old-swipe")
                    swipe(screen, 3, 1)
                    desk.measure("first-fresh-switch")
                    swipe(screen, 3, -1)
                    desk.measure("focus-return")
                    swipe(screen, 4, 1)
                    desk.measure("window-return")
                with desk.lock():
                    result["cycles"].append(cycle(desk))
                    swipe(screen, 4, -1)
                    desk.measure("wake-locked-swipe")
                result["graphics"], image = advance()
                result["copied"].append(presentation.test_window(desk, "copy", image, 2))
                with desk.gestures("no-contacts"):
                    swipe(screen, 4, -1)
                    desk.measure("first-fresh-move")
                    swipe(screen, 4, 1)
                    desk.measure("final-return")
            result["presentation"] = presentation.compare(desk)
        require(server.poll() is None, "Software server did not survive resume")
    result["distinct"] = {key: len(items) for key, items in history.items()}
    Path("/out/mobile.json").write_text(json.dumps(result, indent=2) + "\n")
