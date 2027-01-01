"""Build a disposable /usr from the planned files, without running install hooks."""

import base64
import collections
import hashlib
import os
import subprocess
import sys
from pathlib import Path

from packages import ARCH, DATA, SIGNER, WORK, check, command

POOL = Path("/scratch/pool")
TREE = Path("/scratch/tree")
OMARCHY = "40DFB630FF42BCFFB047046CF0134EE680CAC571"


def ring():
    path = next(DATA.glob("omarchy-keyring-*.zst"))
    value = subprocess.check_output(["bsdtar", "-xOf", path, "usr/share/pacman/keyrings/omarchy.gpg"])
    result = WORK / "omarchy.gpg"
    if value.startswith(b"-----BEGIN "):
        file = WORK / "omarchy.asc"
        file.write_bytes(value)
        command("gpg", "--batch", "--no-options", "--dearmor", "--output", result, file)
    else:
        result.write_bytes(value)
    return result


def validate(entries):
    key = ring()
    signatures = {}
    for row in (WORK / "signatures").read_text().splitlines():
        repo, filename, armored = row.split(" ", 2)
        signatures[(repo, filename)] = armored
    check(len(signatures) == len(entries) > 0, "incomplete signature list")
    counts = collections.Counter()
    for repo, filename, sha, size in entries:
        file = POOL / filename
        check(
            file.parent == POOL and not file.is_symlink() and file.stat().st_size == int(size),
            "incorrect package archive",
        )
        with file.open("rb") as f:
            check(hashlib.file_digest(f, "sha256").hexdigest() == sha, "package mismatch")
        encoded = signatures[(repo, filename)]
        separate = DATA / (filename + ".sig")
        if len(encoded) > 20:
            payload = base64.b64decode(encoded, validate=True)
        else:
            check(repo == "omarchy" and separate.is_file(), "missing package signature " + filename)
            payload = separate.read_bytes()
        expected, public = (OMARCHY, key) if repo == "omarchy" else (SIGNER, WORK / "public.gpg")
        p = subprocess.run(
            ["gpgv", "--keyring", public, "--status-fd", "1", "-", file],
            capture_output=True,
            input=payload,
            timeout=22,
            check=False,
        )
        records = [s.split() for s in p.stdout.decode().splitlines() if s.startswith("[GNUPG:] VALIDSIG ")]
        if p.returncode or len(records) != 1 or records[0][-1] != expected:
            print(
                filename,
                p.returncode,
                [v[-1] for v in records],
                p.stderr.decode(errors="replace")[-185:],
                file=sys.stderr,
            )
            raise RuntimeError("signature check failed")
        metadata = command("bsdtar", "-xqOf", file, ".PKGINFO").stdout.splitlines()
        fields = dict(
            line.split(" = ", 1) for line in metadata if line.startswith(("pkgname = ", "pkgver = ", "arch = "))
        )
        check(
            fields["arch"] in ("any", "aarch64")
            and filename.startswith("{pkgname}-{pkgver}-{arch}.pkg.tar.".format(**fields)),
            "package metadata mismatch",
        )
        counts[repo] += 1
    return dict(counts)


def assemble(entries):
    # Keep only ordinary userspace in a fresh no-suid scratch disk. No /etc, home or boot.
    def unpack(file, *paths):
        p = command(
            "bsdtar",
            "-xf",
            file,
            "-C",
            TREE,
            "--no-same-owner",
            "--no-same-permissions",
            *paths,
            required=False,
        )
        if (
            p.returncode
            and "Not found in archive" in p.stderr
            and all(("Not found in archive" in line or "Error exit" in line) for line in p.stderr.splitlines())
        ):
            return False
        if p.returncode:
            print(file.name, p.stderr[-410:], file=sys.stderr)
            raise RuntimeError("failed to stage /usr")
        return True

    check(unpack(DATA / ARCH, "./usr"), "base does not contain /usr")
    count = sum(unpack(POOL / filename, "usr") for _, filename, _, _ in entries)
    for prefix in ("bin", "sbin", "lib", "lib64"):
        (TREE / prefix).symlink_to("usr/" + ("bin" if prefix in ("bin", "sbin") else "lib"))
    for folder in ("etc", "tmp", "var", "run", "proc", "dev"):
        (TREE / folder).mkdir()
    return count


def run(entries):
    check(
        os.getuid() == 65534
        and TREE.is_dir()
        and Path("/sys/block/vde/serial").read_text().strip() == "lab-packages",
        "offline package guest only",
    )
    signatures = validate(entries)
    print("Package signatures", signatures, file=sys.stderr, flush=True)
    count = assemble(entries)
    return {"verified": signatures, "with_usr": count, "hooks_run": False, "metadata": len(entries)}
