"""Run controlled comparisons in separate, networkless ARM64 guests."""
import argparse
from contextlib import contextmanager
import io
import json
from pathlib import Path
import tarfile
import tempfile

from build import HERE, WORK, LOCK, REFRESH, sha256, validate_artifacts
from run import acceleration, blank_file, boot

ROOT = HERE.parent
PHASES = {"firstboot": ("novt", "vt"), "touch": ("baseline", "devices", "refresh"),
          "live": ("liveold", "livenew"), "bridge": ("bridge",), "isolated": ("isolated",),
          "session": ("session",), "plugin": ("unbound", "plugin")}
SCRIPTS = {
    "firstboot": ("start.sh", "result.sh", "marker.sh", "seat.c"),
    "plugin": ("build.sh", "bind.lua"),
    "bridge": ("window.c", "bridge.py"),
    "live": ("install.sh", "devices.py", "probe.py"),
    "isolated": ("install.sh", "devices.py", "probe.py", "desktop.sh", "rotate.py", "channel.py", "split_test.py"),
    "session": ("install.sh", "devices.py", "probe.py", "desktop.sh", "channel.py", "split_test.py",
                "session_trial.py", "contacts.py", "lock_fixture.c"),
    "touch": ("install.sh", "devices.py", "probe.py", "desktop.sh", "rotate.py"),
}


@contextmanager
def guest_archive(folder):
    hashes = {}
    with tarfile.open(folder / "input.tar", "w", format=tarfile.GNU_FORMAT) as bundle:
        def add(source, name, digest=None):
            if not source.is_file() or source.is_symlink() or name in hashes:
                raise ValueError(name)
            actual = sha256(source)
            if digest and actual != digest:
                raise ValueError("Input digest mismatch " + name)
            hashes[name] = actual
            bundle.add(source, arcname=name, recursive=False)

        yield bundle, add, hashes


def pack(folder, project, extra=None):
    with guest_archive(folder) as (bundle, add, hashes):
        add(HERE / "guest/init", "guest/init")
        if project != "firstboot":
            add(HERE / "guest/desktop-init.sh", "guest/start.sh")
            add(ROOT / "touch/inputs.py", "guest/inputs.py")
        for fname in SCRIPTS[project]:
            add(ROOT / ("touch" if project in ("live", "isolated", "session") else project) / fname, "guest/" + fname)
        add(WORK / "src/omarchy.tar.gz", "omarchy.tar.gz", LOCK["omarchy"]["sha256"])
        group, dst = ("login", "packages") if project == "firstboot" else ("edge", "desktop")
        for name, digest in LOCK[group].items():
            if name != Path(name).name:
                raise ValueError(name)
            add(WORK / "repo/packages" / name, dst + "/" + name, digest)
        if project == "plugin":
            cfg = json.loads((ROOT / "plugin/inputs.json").read_text())
            for entry, digest in {**cfg["sources"], **cfg["packages"]}.items():
                name = Path(entry).name
                add(WORK / "plugins" / name, "tools/" + name, digest)
            for name in ("devices.py", "desktop.sh", "rotate.py"):
                add(ROOT / "touch" / name, "guest/" + name)
        if project == "live":
            add(ROOT / "session_check.py", "guest/session_check.py")
        if project == "session":
            protocols = ROOT / "third_party/hyprland-protocols"
            lock = json.loads((protocols / "source.json").read_text())
            add(protocols / "hyprland-lock-notify-v1.xml", "guest/lock-notify.xml", lock["sha256"])
        if project in ("touch", "live", "isolated", "session"):
            if REFRESH["parent"] != LOCK["candidate"]["commit"]:
                raise ValueError("Expected the original contribution as the parent")
            for pr, change in [("26041", LOCK["candidate"]), ("26044", REFRESH)]:
                name = pr + ".patch"
                add(ROOT / "third_party/omarchy" / name, name, change["patch_sha256"])
                data = "".join(f"{digest}  {key}\n" for key, digest in change["files"].items()).encode()
                entry = tarfile.TarInfo(pr + ".sha256")
                entry.size = len(data)
                bundle.addfile(entry, io.BytesIO(data))
        if extra:
            extra(add)
    return hashes


def kernel_delta():
    def config(name):
        path = WORK / "kernel" / name / "virt.generated.config"
        return dict(line.split("=", 1) for line in path.read_text().splitlines() if line.startswith("CONFIG_"))
    on, off = config("result"), config("result-novt")
    if on.get("CONFIG_EXPERT") != "y" or off.get("CONFIG_EXPERT") != "y":
        raise ValueError("Rebuild both kernels with matching CONFIG_EXPERT")
    return {name: [on.get(name), off.get(name)] for name in sorted(on.keys() | off.keys())
            if on.get(name) != off.get(name)}


def experiment(folder, project, accel):
    lab = folder / project
    lab.mkdir()
    if project == "firstboot":
        (lab / "kernel-delta.json").write_text(json.dumps(kernel_delta(), indent=2) + "\n")
    sources = pack(lab, project)
    blank_file(lab / "home.img", 1)
    images = {}
    for phase in PHASES[project]:
        image_dir = WORK / "kernel" / ("result" if phase == "vt" else "result-novt")
        images[phase] = validate_artifacts(image_dir)
        config = (image_dir / "virt.generated.config").read_text().splitlines()
        if ("CONFIG_VT=y" in config) != (phase == "vt"):
            raise ValueError("Unexpected VT setting for " + phase)
        boot(lab, phase, accel, 300, image_dir=image_dir, output_mib=16,
             panel=project in ("touch", "plugin", "isolated", "session"))
    manifest = {"inputs": sources, "artifacts": images}
    (lab / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    (lab / "input.tar").unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", nargs="?", choices=[*PHASES, "core", "all"], default="core")
    args = parser.parse_args()
    accel = acceleration()
    results = WORK / "results"
    results.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="run-", dir=results))
    print("Run directory", folder, flush=True)
    from report import summarize
    projects = {"core": [p for p in PHASES if p != "plugin"], "all": list(PHASES)}.get(args.case, [args.case])
    for project in projects:
        experiment(folder, project, accel)
        summarize(folder, project)


if __name__ == "__main__":
    main()
