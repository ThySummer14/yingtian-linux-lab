"""Read-only dependency resolution inside an air-gapped Arch Linux ARM guest."""

import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

DATA = Path("/lab/data")
WORK = Path("/tmp/arch-audit")
SIGNER = "68B3537F39A313B3E574D06777193F152BDBE6A6"
ARCH = "ArchLinuxARM-aarch64-latest.tar.gz"


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def command(*args, required=True):
    p = subprocess.run(args, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=100, check=False)
    if required and p.returncode:
        print(p.stderr[-620:], file=sys.stderr)
        raise RuntimeError(str(args[0]) + " failed")
    return p


def verify():
    # The keyring is only a reader input. Validate the complete signing fingerprint.
    bundle = next(DATA.glob("archlinuxarm-keyring-*.xz"))
    public = WORK / "public.gpg"
    with tarfile.open(bundle) as archive:
        armor = WORK / "public.asc"
        armor.write_bytes(archive.extractfile("usr/share/pacman/keyrings/archlinuxarm.gpg").read())
    command("gpg", "--batch", "--no-options", "--dearmor", "--output", public, armor)
    signature = DATA / (ARCH + ".sig")

    def signature_ok(target):
        proc = command("gpgv", "--keyring", public, "--status-fd", "1", signature, target, required=False)
        if target.name == ARCH and proc.returncode:
            print(proc.returncode, proc.stderr[-300:], file=sys.stderr)
        matches = re.findall(r"^\[GNUPG:\] VALIDSIG ([A-F0-9]+) ", proc.stdout, re.MULTILINE)
        return proc.returncode == 0 and matches == [SIGNER]

    check(signature_ok(DATA / ARCH), "Base signature or signing fingerprint differs")
    check(not signature_ok(DATA / "core.db"), "Wrong archive accepted")
    return {"fingerprint": SIGNER, "valid": True, "wrong_input_rejected": True}


def databases():
    (WORK / "sync").mkdir()
    for repo in ("omarchy", "core", "extra", "alarm", "aur"):
        (WORK / "sync" / (repo + ".db")).write_bytes((DATA / (repo + ".db")).read_bytes())
    count = 0
    with tarfile.open(DATA / ARCH, mode="r|gz", bufsize=2**20) as base:
        for m in base:
            if m.name == "./etc/pacman.conf" and m.isfile():
                (WORK / "base.conf").write_bytes(base.extractfile(m).read())
            dest = re.fullmatch(
                r"(?:\./)?var/lib/pacman/(local/[+A-Za-z0-9_.@:-]+/(?:desc|files)|local/ALPM_DB_VERSION)",
                m.name,
            )
            if dest and m.isfile():
                check(m.size <= 8 * 1024 * 1024, "unexpected metadata size")
                f = WORK / dest[1]
                f.parent.mkdir(exist_ok=True, parents=True)
                f.write_bytes(base.extractfile(m).read())
                count += int(f.name == "desc")
    check(count > 40, "missing installed package database")
    return count


def declarations():
    inner = (WORK / "kit/scripts/build-rootfs-inner.sh").read_text()

    def group(name):
        matches = re.findall(r"^" + name + r"=\(\n(.*?)^\)", inner, re.MULTILINE | re.DOTALL)
        check(len(matches) == 1, "missing group")
        return matches[0].split()

    core, extras = group("CORE_PKGS"), group("EXTRA_PKGS")
    platform = [x.split("#")[0].strip() for x in (DATA / "android.packages").read_text().splitlines()]
    groups = {"core": core, "extras": extras, "platform": list(filter(bool, platform))}
    check(
        all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+_.-]*", name) for rows in groups.values() for name in rows),
        "unexpected package",
    )
    return groups


def resolution(groups):
    # Match the build script's repository order. Use only local database files.
    cfg = WORK / "pacman.conf"
    # Inherit the verified base policy verbatim. No install or sync. Only pinned metadata.
    stock = (WORK / "base.conf").read_text()
    (policy,) = re.findall(r"^SigLevel\s*=.*$", stock, re.MULTILINE)
    check(policy.split() == ["SigLevel", "=", "Required", "DatabaseOptional"], "unexpected base policy")
    repos = re.findall(r"^\[(\w+)\]", stock, re.MULTILINE)[1:] + ["omarchy"]
    cfg.write_text(
        "[options]\nArchitecture = aarch64\n"
        + policy
        + "\n"
        + "".join(f"[{name}]\nServer = file:///nonexistent\n" for name in repos)
    )
    args = [
        "pacman",
        "--config",
        cfg,
        "--dbpath",
        WORK,
        "--logfile",
        WORK / "plan.log",
        "--cachedir",
        WORK,
        "--noconfirm",
    ]
    base = command(*args, "-Qq")
    check(len(base.stdout.splitlines()) > 40, "pacman cannot see the existing base packages")
    (ignored,) = re.findall(
        r"^pacman -Syu .*?--ignore ([a-z0-9,-]+)",
        (WORK / "kit/scripts/build-rootfs-inner.sh").read_text(),
        re.MULTILINE,
    )

    def solve(names, upgrade=False):
        flags = ["-Sup", "--ignore", ignored] if upgrade else ["-Sp"]
        proc = command(*args, *flags, "--needed", "--print-format", "%r %n %v %s", *names, required=False)
        rows = [s.split() for s in proc.stdout.splitlines() if s.strip()]
        missing = re.findall(r"target not found: (\S+)", proc.stderr)
        result = {"exit": proc.returncode, "not_found": sorted(missing)}
        if proc.returncode:
            if not missing:
                print("Solver refusal", proc.stderr[-470:], file=sys.stderr)
        else:
            check(all(len(r) == 4 and r[-1].isdigit() for r in rows), "unexpected result format")
            result.update(count=len(rows), download_bytes=sum(int(r[-1]) for r in rows))
        return result

    explicit = sorted(set(groups["core"] + groups["extras"]))
    cases = {"core": groups["core"], "all": explicit, "platform": groups["platform"]}
    results = {key: solve(value) for key, value in cases.items()}
    results["upgrade"] = solve([], True)
    results["combined"] = solve(explicit, True)
    if results["combined"]["exit"] == 0:
        proc = command(
            *args, "-Sup", "--ignore", ignored, "--needed", "--print-format", "%r %f %h %s", *explicit
        )
        entries = [line.split() for line in proc.stdout.splitlines() if line.strip()]
        check(len(entries) == results["combined"]["count"], "combined plan changed")
        groups["plan"] = sorted(entries)
        if Path("/lab/guest/userspace.py").exists():
            result = command(
                *args, "-Sup", "--ignore", ignored, "--needed", "--print-format", "%r %f %g", *explicit
            )
            (WORK / "signatures").write_text(result.stdout)
    missing = results["all"]["not_found"]
    if missing:
        results["with_available"] = solve([n for n in explicit if n not in missing])
    check(
        solve(["yingtian-fixture-does-not-exist"])["not_found"] == ["yingtian-fixture-does-not-exist"],
        "negative dependency control failed",
    )
    results["missing_control_rejected"] = True
    results["requested"] = {k: len(v) for k, v in groups.items() if k != "plan"}
    return results


def stage():
    kit = WORK / "kit"

    def launch(sub):
        return [
            sys.executable,
            "-I",
            "-B",
            DATA / "yingtian.pyz",
            sub,
            "--cache",
            DATA,
            "--dest",
            kit,
            "--json",
        ]

    result = json.loads(command(*launch("stage-linux")).stdout)
    check(json.loads(command(*launch("check-stage")).stdout) == result, "stage mismatch")
    builder = kit / "scripts/build-rootfs.sh"
    check("Usage:" in command(builder, "--help").stdout, "not directly runnable")
    for file in (
        "install.sh",
        "build-rootfs.sh",
        "build-rootfs-device.sh",
        "build-rootfs-inner.sh",
        "update-o3.sh",
    ):
        command("bash", "-n", kit / "scripts" / file)
    result.update(builder_help=True, syntax=5)
    return result


def main():
    check(
        os.getuid() == 65534
        and "yingtian_lab=1" in Path("/proc/cmdline").read_text().split()
        and Path("/sys/block/vdb/serial").read_text().strip() == "lab-input"
        and os.uname().release.endswith("-yingtian-lab-suspend"),
        "fixture only",
    )
    WORK.mkdir()
    report = {"signature": verify(), "base_packages": databases(), "stage": stage()}
    groups = declarations()
    report["resolve"] = resolution(groups)
    report["packages"] = groups.pop("plan", [])
    report["names"] = groups
    installed = json.loads(
        command(sys.executable, "-IB", DATA / "yingtian.pyz", "linux-deps", "--database", WORK, "--json").stdout
    )
    local = command("pacman", "--config", WORK / "pacman.conf", "--dbpath", WORK, "-Q").stdout.splitlines()
    native = dict(line.split() for line in local)
    base = set(native)
    pins = {}
    for _, filename, _, _ in report["packages"]:
        name, version, release, _ = filename.rsplit("-", 3)
        pins[name] = version + "-" + release
    check(set(installed) == set(groups), "Missing group")
    for group, names in groups.items():
        missing = set(names) - base
        expected = {"requested": len(names), "present": len(base & set(names)), "missing": sorted(missing)}
        expected["different_version"] = sorted(n for n in names if n in native and native[n] != pins[n])
        check(installed[group] == expected, "base package inventory mismatch")
    report["base_inventory"] = {k: v["present"] for k, v in installed.items()}
    if Path("/lab/guest/userspace.py").exists():
        sys.path.insert(0, "/lab/guest")
        import userspace

        report["userspace"] = userspace.run(report["packages"])
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
