"""Return checks in an isolated, disposable AVD only. Never direct fixture writes to a real device."""

import argparse
import shlex
import sys
import tempfile
import time
from pathlib import Path

from deploy import backup, plan
from deploy.common import Problem, json_text, publish, require
from deploy.lab.android import ephemeral_target

from . import android

ROOT = Path(__file__).resolve().parents[1]


def network_controls(target, check):
    """The lab has no external route. Exercise Android's actual awk with artificial records."""
    caps = "INTERNET&NOT_SUSPENDED&VALIDATED"

    def row(number, capabilities):
        return f"  NetworkAgentInfo{{network{{{number}}} test nc{{[ Transports: WIFI Capabilities: {capabilities} ]}}}}\n"

    defaults = "Active default network: 8\nCurrent Networks:\n"
    selected = row(8, caps)
    controls = {
        "validated": (defaults + selected, "validated"),
        "other_network": (defaults + row(9, caps) + row(8, "INTERNET&NOT_SUSPENDED"), "unvalidated"),
        "portal": (defaults + row(8, caps + "&CAPTIVE_PORTAL"), "unvalidated"),
        "suspended": (defaults + row(8, "INTERNET&VALIDATED"), "limited"),
        "offline": ("Active default network: none\nCurrent Networks:\n" + selected, "none"),
        "history": (defaults + "Events:\n" + selected, "unknown"),
        "ambiguous": (defaults + selected * 2, "unknown"),
        "unsupported": ("No readable capabilities\n", "unknown"),
    }
    result = {}
    for name, (data, expected) in controls.items():
        check()
        code, line = target.shell("awk " + shlex.quote(android.NETWORK), payload=data.encode())
        require(code == 0 and line == "network=" + expected, "unexpected network verdict for " + name)
        result[name] = expected
    return result


def exercise(call, info, scratch):
    target, check, _ = ephemeral_target(call)

    def guard(fields):
        check()
        require(fields["emulator"] is True and fields["abi"] == "arm64-v8a", "isolated ARM64 emulator only")

    def wait_screen(on):
        for _ in range(24):
            row = android.sample(target, guard)
            if android.passed(row) if on else all(row[k] is False for k in ("awake", "display", "unlocked")):
                return
            time.sleep(0.25)
        raise Problem("AVD did not reach the expected display and keyguard states.")

    def key(value):
        check()
        require(value in ("SLEEP", "WAKEUP"), "unexpected key")
        call(["shell", "input", "keyevent", "KEYCODE_" + value])
        wait_screen(value == "WAKEUP")

    wait_screen(True)
    baseline = target.scan()
    controls = network_controls(target, check)
    # Only this fixture writes. Two local backups have identical names and lengths, one different byte.
    folder = "Documents/画稿 ' test"
    filename = "稿件 01.dat"
    payload = bytes(range(256)) * 16
    remote = backup.safe_folder(folder)
    check()
    require(target.shell("mkdir " + backup.quote(remote))[0] == 0, "fixture mkdir failed")
    check()
    write = "set -C; cat > " + backup.quote(remote + "/" + filename)
    require(target.shell(write, payload=payload)[0] == 0, "fixture write failed")
    copy, altered = scratch / "copy", scratch / "different"
    original = backup.export_files(target, folder, copy, check)
    other = scratch / "export"
    other.mkdir()
    (other / filename).write_bytes(payload[:-1] + b"\x00")
    require(backup.backup_local(other, altered) == original, "expected equally sized copies")

    def assess(reference):
        return android.assess(target, samples=2, folder=folder, reference=reference, guard=guard)

    before = assess(copy)
    key("SLEEP")
    sleeping = assess(copy)
    service_only = plan.compare(baseline, target.scan())["services"]
    key("WAKEUP")
    awake = assess(copy)
    changed = assess(altered)
    check()
    require(service_only is True, "baseline service comparison did not pass during sleep")
    require(before["ready"] and awake["ready"], "AVD did not regain its original health")
    require(not sleeping["ready"] and sleeping["export"] == "skipped", "asleep check must skip files")
    require(not changed["ready"] and changed["export"] == "different", "same-size change missed")
    require(
        all(
            row["services"]
            and row["input"]
            and row["storage"]
            and all(row[k] is False for k in ("awake", "display", "unlocked"))
            for row in sleeping["samples"]
        ),
        "unexpected sleeping state",
    )
    require(not android.evaluate(awake["samples"], True, awake["export"])["ready"], "AVD reported online")
    # The private emulator server remains alive across the restart. A real user
    # must invoke the read-only command again after an ADB transport change.
    previous = target
    count = previous.query("settings get global boot_count")
    require(count.isdecimal(), "AVD boot counter unavailable")
    check()
    call(["reboot"], limit=15, must=False)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        time.sleep(1)
        rc, state = call(
            ["shell", "getprop sys.boot_completed; settings get global boot_count"], limit=6, must=False
        )
        if rc == 0 and state.splitlines() == ["1", str(int(count) + 1)]:
            break
    else:
        raise Problem("AVD did not finish one new boot")
    target, check, _ = ephemeral_target(call)
    try:
        previous.same()
    except Problem:
        pass
    else:
        raise Problem("old transport still accepted after AVD reboot")
    wait_screen(True)
    restarted = assess(copy)
    require(restarted["ready"] and restarted["export"] == "matched", "export not recovered after reboot")
    return {
        "schema": 1,
        "environment": {key: info[key] for key in ("abi", "api", "variant", "page_bytes", "renderer")},
        "isolated_avd": True,
        "services_passed_asleep": service_only,
        "old_transport_rejected_after_reboot": True,
        "network_controls": controls,
        "cases": {
            "before": before,
            "sleep": sleeping,
            "wake": awake,
            "one_byte_difference": changed,
            "reboot": restarted,
        },
    }


def main():
    require(__debug__, "lab guards require Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a new privacy-filtered report")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "idroid/phase2"))
    from android_vm import session

    with session(driver="host", ram_mib=3072) as (call, info), tempfile.TemporaryDirectory() as scratch:
        result = exercise(call, info, Path(scratch))
    if args.output:
        publish(args.output, json_text(result))
    else:
        print(json_text(result), end="")


if __name__ == "__main__":
    main()
