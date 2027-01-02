# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the real patched Rust floor with a trusted local test build, without a GPU."""

import argparse
import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

PINS = {
    "floor.rs": "2a52c3e951dee858b8fb62e1bb596f88e6b52327002822fdbc8b5c1e1684cf74",
    "tests/floor.rs": "20707f30d16d53437eb61712cf88fca81b6f5c8082a1cd8a52eb66d81b83e503",
}
EXTERNS = ("ash", "libc", "metal2vulkan", "metal2vulkan_devtools", "serde_json", "sha2")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="trusted patched metal2vulkan with host test dependencies")
    args = parser.parse_args()
    repo = args.source.resolve()
    src = repo / "crates/metal2vulkan-runtime/src"
    for path, digest in PINS.items():
        if hashlib.sha256((src / path).read_bytes()).hexdigest() != digest:
            parser.error("the original patched floor and test fixture must match the pins")

    with tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="floor-") as td:
        work = Path(td)
        shutil.copytree(src, work / "src")
        with (work / "src/tests/floor.rs").open("ab") as out:
            out.write(b"\n" + Path(__file__).with_name("floor_cases.rs").read_bytes())
        # Cargo caches either under deps/ or separately by package in build/*/*/out/.
        target = repo / "target/debug"
        paths = [target / "deps", *sorted(target.glob("build/*/*/out"))]
        exe = work / "cases"
        cmd = ["rustc", "--edition=2021", "--test", "src/lib.rs", "-o", str(exe)]
        for path in paths:
            cmd += ["-L", f"dependency={path}"]
        for name in EXTERNS:
            libs = {p.resolve() for path in paths for p in path.glob(f"lib{name}-*.rlib")}
            if len(libs) != 1:
                parser.error(f"expected one trusted host debug rlib for {name}")
            lib = libs.pop()
            cmd += ["--extern", f"{name}={lib}"]
            if lib.with_suffix(".rmeta").is_file():
                cmd += ["--extern", f"{name}={lib.with_suffix('.rmeta')}"]
        env = dict(os.environ, TMPDIR=td, CARGO_MANIFEST_DIR=td, CARGO_PKG_VERSION="0.2.0")
        subprocess.run(cmd, cwd=work, env=env, check=True)
        run = subprocess.run(
            [exe, "tests::floor::continuity_", "--test-threads=1"],
            check=False,
            cwd=work,
            env=env,
            stdout=subprocess.PIPE,
            text=True,
        )
        print(run.stdout, end="")
        if run.returncode or "4 passed; 0 failed" not in run.stdout:
            raise SystemExit("expected four successful floor controls")


if __name__ == "__main__":
    main()
