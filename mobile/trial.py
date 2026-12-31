"""Run the optional GPU and suspend experiments on a networkless ARM64 VM."""
import argparse
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vm"))
from build import LOCK, REFRESH, WORK, arch_mirrors, check, validate_artifacts
from mobile.checks import check_mobile, verify_output
from experiment import guest_archive, pack
from run import acceleration, blank_file, boot

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EXTRA = json.loads((HERE / "inputs.json").read_text())
DESKTOPS = ("resume", "combined", "wsi")
PHASES = {"graphics": ("plain", "shared"), "power": ("power",), "resume": ("resume",),
          "combined": ("combined",), "wsi": ("arch", "omarchy")}


def dependencies(project, case):
    groups = []
    if project in ("power", "combined"):
        groups.append("arch_power")
    if project != "power":
        groups.append("arch_graphics")
        if case != "arch":
            groups.append("omarchy")
    for group in groups:
        for source, sha in EXTRA[group].items():
            name = Path(source).name
            urls = arch_mirrors(source)
            if group == "omarchy":
                urls = [f"https://pkgs.omarchy.{tld}/edge/aarch64/{name}" for tld in ("org", "cn")]
            yield (WORK / "addons" / name, sha, urls), group


def prepare(folder, project, case, fetch):
    files = list(dependencies(project, case))
    for item, _ in files:
        check(item, fetch)

    def supplement(add):
        for (path, digest, _), group in files:
            add(path, "mobile/" + group + "/" + path.name, digest)
        scripts = ["clockcheck.py", "write-report.sh"]
        if project in ("power", "combined"):
            scripts.extend(("sleep-init.sh", "sleep_trial.py", "backlight.py"))
        if project != "power":
            scripts.extend(("pixels.c", "share.c", "graphics.py"))
        if project in DESKTOPS:
            scripts.extend(("present.c", "presentation.py"))
            if project == "wsi":
                add(HERE / "wsi.py", "guest/resume.py")
            else:
                scripts.append(project + ".py")
        for name in scripts:
            add(HERE / name, "guest/" + name)

    if project in DESKTOPS:
        return pack(folder, "session", supplement)
    with guest_archive(folder) as (_, add, hashes):
        add(ROOT / "vm/guest/init", "guest/init")
        if project == "power":
            add(ROOT / "touch/inputs.py", "guest/inputs.py")
        add(HERE / "start.sh", "guest/start.sh")
        add(WORK / "src/omarchy.tar.gz", "omarchy.tar.gz", LOCK["omarchy"]["sha256"])
        supplement(add)
    return hashes


def kernel(shared):
    path = WORK / "kernel" / ("result-udmabuf" if shared else "result-suspend")
    artifacts = validate_artifacts(path)
    flags = set((path / "virt.generated.config").read_text().splitlines())
    wanted = {"CONFIG_PM_SLEEP=y", "CONFIG_SUSPEND=y", "CONFIG_RTC_DRV_PL031=y",
              "CONFIG_RTC_INTF_SYSFS=y", "# CONFIG_VT is not set"}
    if not wanted.issubset(flags) or ("CONFIG_UDMABUF=y" in flags) != shared:
        raise ValueError("Wrong power or graphics kernel")
    return path, artifacts, flags


def collect(lab, name):
    path = lab / (name + ".tar")
    data = verify_output(path, (lab / (name + ".log")).read_text(errors="replace"))
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        member = archive.getmember("./mobile.json")
        if not member.isfile() or member.size > 256 * 1024:
            raise ValueError("Unexpected measurement")
        return json.loads(archive.extractfile(member).read())


def run(folder, project, fetch=False, allow_reset=False):
    report = {"project": project, "target": "aarch64 virt", "base": LOCK["omarchy"]["commit"], "phases": {}}
    if project in DESKTOPS:
        report.update(candidate=LOCK["candidate"]["commit"], refresh=REFRESH["commit"])
        report["gpu_no_reset"] = not allow_reset
    if project == "graphics":
        _, _, first = kernel(False)
        _, _, second = kernel(True)
        report["configuration_delta"] = sorted(first ^ second)
        if report["configuration_delta"] != ["# CONFIG_UDMABUF is not set", "CONFIG_UDMABUF=y"]:
            raise ValueError("The paired kernels must differ only in CONFIG_UDMABUF")
    for case in PHASES[project]:
        phase = "resume" if project in DESKTOPS else case
        lab = folder / project if project == case else folder / project / case
        lab.mkdir(parents=True)
        inputs = prepare(lab, project, case, fetch)
        blank_file(lab / "home.img", 1)
        image, artifacts, _ = kernel(phase in ("shared", "resume"))
        print(f"Booting {project}/{case} with the {phase} guest profile", flush=True)
        boot(lab, phase, acceleration(), 140, image_dir=image, output_mib=16,
             panel=phase == "resume", gpu_no_reset=report.get("gpu_no_reset"))
        report["phases"][case] = collect(lab, phase)
        manifest = {"inputs": inputs, "artifacts": artifacts}
        (lab / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
        (lab / "input.tar").unlink()
    path = folder / (project + ".json")
    path.write_text(json.dumps(report, indent=2) + "\n")
    check_mobile(report, project, gpu_no_reset=not allow_reset)
    if project == "wsi":
        raise SystemExit(f"KNOWN FAILURE  default window presentation failed on the CPU proxy. See {path}")
    print("PASS", path, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", nargs="?", choices=[*PHASES, "core", "all"], default="core")
    parser.add_argument("--fetch", action="store_true", help="fetch missing pinned supplementary packages")
    parser.add_argument("--allow-gpu-reset", action="store_true",
                        help="resume only, disable QEMU's PCIe no-soft-reset bit for diagnosis")
    args = parser.parse_args()
    if args.allow_gpu_reset and args.project != "resume":
        parser.error("--allow-gpu-reset applies only to the resume comparison")
    acceleration()
    results = WORK / "results"
    results.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix="mobile-", dir=results))
    print("Run directory", folder, flush=True)
    choices = {"all": PHASES, "core": [p for p in PHASES if p != "wsi"]}
    for project in choices.get(args.project, (args.project,)):
        run(folder, project, args.fetch, args.allow_gpu_reset)


if __name__ == "__main__":
    main()
