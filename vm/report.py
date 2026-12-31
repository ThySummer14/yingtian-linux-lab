"""Read only the named measurements from a lab run. Never unpack the guest tar."""
import argparse
import json
from pathlib import Path
import sys
import tarfile

from build import HERE, LOCK, REFRESH
from experiment import PHASES
sys.path.insert(0, str(HERE.parent))
from verify import check_report


def login(read):
    def fields(name):
        return dict(line.split("=", 1) for line in read(name + ".txt").splitlines())

    owner = {key: fields(key) for key in ("plain", "pending", "wipe")}
    login = {}
    for key in ("reset", "existing"):
        record = fields("greetd-" + key)
        record["tty_missing"] = "terminal: unable to open: ENOENT" in read(key + ".log")
        record["vt1"] = "vt = 1" in read(key + ".toml").splitlines()
        login[key] = record
    return {"kernel": read("release"), "tty1": read("tty1"), "owner": owner, "greetd": login,
            "seat": {"socket": read("socket.txt"), "unit": read("seat-enabled.txt"),
                     "video": fields("video"), "member": fields("member")}}


def desktop(read):
    info = json.loads(read("version.json"))
    return {"hyprland": info["version"], "hyprland_commit": info["commit"],
            "config_errors": bool(read("configerrors.txt")), "exit": int(read("exit-status.txt")),
            "actions": read("actions.txt").splitlines()}


def plugin(read, bound):
    record = desktop(read)
    plugins = json.loads(read("plugins.json"))
    record["modules"] = {p["name"]: p["version"] for p in plugins}
    record["controls"] = dict(line.split("=", 1) for line in read("control.txt").splitlines())
    if bound:
        record["rotations"] = json.loads(read("rotations.json"))
    return record


def touch(read, phase):
    raw = json.loads(read("access.json"))
    stages = {}
    for stage, evidence in raw.items():
        nodes = evidence["nodes"]
        # Retain every tested device and access mode. Drop transient event numbers.
        names = {v["node"]: k for k, v in nodes.items()}
        if len(names) != len(nodes):
            raise ValueError("Duplicate device")
        meta = {}
        for name, record in nodes.items():
            tags = [k for k in ("keyboard", "tablet", "touchscreen") if record[k] == "1"]
            meta[name] = [record["uid"], record["group"], record["mode"], *tags]
        users = evidence["users"]
        for user in users.values():
            user["trackers"] = [names[path] for path in user.get("trackers", [])]
        stages[stage] = {"nodes": meta, "users": users}
    test = read("tablet.log").splitlines()
    live = phase in ("liveold", "livenew")
    if phase == "session":
        result = json.loads(read("session.json"))
    else:
        result = {} if live else desktop(read)
    result.update(stages=stages, tablet_tests=sum(line.startswith("ok - ") for line in test),
                  skipped_or_failed=any("# SKIP" in line or line.startswith("not ok") for line in test))
    if phase != "baseline":
        for number, info in [("26041", LOCK["candidate"]), ("26044", REFRESH)]:
            if number == "26044" and phase not in ("refresh", "livenew", "isolated", "session"):
                continue
            result["verified_" + number] = sorted(read(number + ".log").splitlines()) == sorted(
                name + ": OK" for name in info["files"])
        if not live and phase != "session":
            result["rotations"] = json.loads(read("rotations.json"))
    if phase == "isolated":
        lines = read("dispatch.log").splitlines()
        result["channel"] = {
            "reader_ready": "reader-ready" in read("reader.log").splitlines(),
            "dispatcher_ready": lines[0] == "dispatcher-ready",
            "codes": lines[1:-1], "eof": lines[-1] == "eof",
        }
    if live or phase in ("isolated", "session"):
        calls = read("service-requests.log").splitlines()
        result["first_boot_started"] = any(cmd.startswith("start ") for cmd in calls)
    return result


def measure(folder, project, phase):
    with tarfile.open(folder / (phase + ".tar"), "r:") as archive:
        def read(name):
            entry = archive.getmember("./" + name)
            if not entry.isfile() or entry.size > 1500000:
                raise ValueError(name)
            return archive.extractfile(entry).read().decode().strip()

        if project == "plugin":
            return plugin(read, phase == "plugin")
        if project == "bridge":
            return json.loads(read("bridge.json"))
        return login(read) if project == "firstboot" else touch(read, phase)


def summarize(folder, project):
    lab = folder / project
    report = {
        "project": project, "target": "aarch64 virt", "base": LOCK["omarchy"]["commit"],
        "phases": {key: measure(lab, project, key) for key in PHASES[project]},
    }
    if project == "firstboot":
        report["kernel_delta"] = json.loads((lab / "kernel-delta.json").read_text())
    if project in ("touch", "live", "isolated", "session"):
        report["refresh"] = REFRESH["commit"]
        report["candidate"] = LOCK["candidate"]["commit"]
    path = folder / (project + ".json")
    path.write_text(json.dumps(report, indent=2) + "\n")
    check_report(report, project)
    if project == "plugin":
        failed = {name: row["exit"] for name, row in report["phases"].items() if row["exit"]}
        if failed:
            raise SystemExit(f"FAIL  compositor shutdown {failed}. Measurements saved in {path}")
    print("PASS", path, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("project", choices=PHASES)
    args = parser.parse_args()
    summarize(args.folder, args.project)
