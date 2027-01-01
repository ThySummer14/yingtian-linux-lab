"""Real launch/restore shell flow. No Steam, game, proprietary driver or device."""

import socket
import subprocess
from pathlib import Path

import witness
from clockcheck import guard, require, until
from common import BOOM, command, executable


def run(sysroot, ctl, apply):
    guard(("shared",))
    work = Path("/run/game")
    work.mkdir()
    log = work / "events"
    source = (BOOM / "panvk-linux-steam").read_text()
    # Keep Bash's exec and trap behavior. Do not execute a Steam command or pass its switches.
    head, sep, _ = source.partition("exec /usr/bin/steam ")
    require(bool(sep) and head.count("sudo -n /usr/local/bin/o3-game-boost") == 2, "Launcher changed")
    head = head.replace("sudo -n /usr/local/bin/o3-game-boost", "/run/game/boost")
    boost = (BOOM / "o3-game-boost").read_text().replace("/sys/", str(sysroot) + "/")
    boost = boost.replace("/dev/ntsync", "/run/game/absent")
    executable(work / "boost", '#!/bin/bash\necho "$1" >> /run/game/events\n' + boost)
    executable(
        work / "steam",
        """#!/bin/bash
echo "launch" >> /run/game/events
echo "$VK_DRIVER_FILES" > /run/game/driver
if [ "$OUTCOME" = signal ]; then kill -TERM "$$"; exit 99; fi
if [ "$OUTCOME" = wait ]; then read -r OUTCOME; fi
exit "$OUTCOME"
""",
    )
    script = work / "run"

    def read():
        fields = witness.snapshot(sysroot.parent)["power"]
        return {k: v for k, v in fields.items() if k not in ("ddr_min", "profile")}

    def launch(mode):
        text = head
        if mode == "owner":
            # What if only the first launcher owns the boost while it is running?
            marker = "/run/game/boost on"
            require(text.count(marker) == 1, "Boost entry changed")
            text = text.replace(marker, "exec 9>/run/game/owner\nif flock -n 9; then\n" + marker) + "fi\n"
        script.write_text(text + ("exec " if mode == "original" else "") + "/run/game/steam\n")

    def environment(outcome, requested="panvk"):
        return {
            "PATH": "/usr/bin",
            "HOME": str(work),
            "OUTCOME": outcome,
            "DISPLAY": ":0",
            "O3_GPU_DRIVER": requested,
        }

    def overlap(mode):
        launch(mode)
        apply("balanced")
        before = read()
        log.write_text("")
        with subprocess.Popen(
            ["bash", script], env=environment("wait"), stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        ) as first:
            try:
                until(lambda: "launch" in log.read_text() or first.poll() is not None)
                boosted = read()
                command("bash", script, env=environment("0"))
                require(first.poll() is None, "First launch stopped during the second invocation")
                during = read()
            finally:
                first.communicate(input="0\n", timeout=5)
        require(first.returncode == 0, "First launch failed")
        events, after = log.read_text().splitlines(), read()
        command(work / "boost", "off")
        return {
            "events": events,
            "started_boosted": boosted["policy8"] == "schedutil",
            "boost_held": during == boosted,
            "restored": after == before,
        }

    def test(mode, profile, outcome, requested="panvk"):
        apply(profile)
        before = read()
        snap = witness.snapshot(sysroot.parent)
        log.write_text("")
        launch(mode)
        env = environment(outcome, requested)
        proc = subprocess.run(["bash", script], capture_output=True, check=False, timeout=6, env=env)
        wanted = {"0": 0, "7": 7, "signal": -15 if mode == "original" else 143}
        require(proc.returncode == wanted[outcome], f"Exit for {mode} {outcome}: {proc.returncode}")
        events = log.read_text().splitlines()
        after = read()
        changed = witness.compare(snap, witness.snapshot(sysroot.parent))["power_changed"]
        # This is equivalent to the separate stop action's boost-off call only.
        if "off" not in events:
            command(work / "boost", "off")
        explicit = read()
        command(ctl, "apply-temp", profile)
        return {
            "exit": proc.returncode,
            "events": events,
            "driver": (work / "driver").read_text().strip(),
            "before": before,
            "after": after,
            "explicit_off": explicit,
            "reapplied": read() == before,
            "witness_changed": changed,
        }

    results = {}
    for mode in ("original", "foreground"):
        rows = {}
        for profile in ("power-saver", "balanced", "performance"):
            rows[profile] = {outcome: test(mode, profile, outcome) for outcome in ("0", "7", "signal")}
        results[mode] = rows
    results["overlap"] = {mode: overlap(mode) for mode in ("original", "foreground", "owner")}
    results["venus_missing"] = test("foreground", "balanced", "0", "venus-rt")["driver"]
    with socket.socket(socket.AF_UNIX) as stub:
        stub.bind("/run/venus/vtest.sock")
        results["venus_present"] = test("foreground", "balanced", "0", "venus-rt")["driver"]
    Path("/run/venus/vtest.sock").unlink()
    return results
