"""Offline macOS replay on the Android Emulator's host-side Mesa Lavapipe. No ADB or VM."""

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from .build import (
    ARCHIVES,
    DELTA,
    HEAD,
    HERE,
    KEY,
    PREFIX,
    REVISIONS,
    TEXTURE_SHA,
    compile_shader,
    env_for,
    private_build,
    series,
)
from .report import CASES, summarize


def execute(root, exe, vk, shader, case):
    loader = vk / "libvulkan.dylib"
    env = {
        **env_for(root),
        "DYLD_LIBRARY_PATH": str(vk),
        "VK_DRIVER_FILES": str(vk / "lvp_icd.json"),
        "VK_LAYER_PATH": str(vk / "layers"),
        "VK_INSTANCE_LAYERS": "VK_LAYER_KHRONOS_validation",
        "VK_KHRONOS_VALIDATION_VALIDATE_SYNC": "true",
        "LP_NUM_THREADS": "2",
        "MESA_SHADER_CACHE_DISABLE": "true",
        "LAB_CASE": case,
    }
    result = subprocess.run([exe, loader, shader], env=env, cwd=root, capture_output=True, timeout=75)
    if result.returncode or result.stderr:
        raise RuntimeError(f"{case}: exit {result.returncode} or diagnostics on stderr; no pass recorded")
    return result.stdout.decode("ascii")


def run(inputs, cargo, vk, root, repeats):
    for child in ("home", "tmp"):
        (root / child).mkdir()
    # Cache writes, build scripts and LLVM scratch files stay separate from existing installations.
    shutil.copytree(cargo / "registry", root / "cargo/registry")
    shader = compile_shader(root)
    logs = {}
    for key, patches in series(inputs).items():
        exe = private_build(root, key, patches, inputs)
        logs[key] = {case: [execute(root, exe, vk, shader, case) for _ in range(repeats)] for case in CASES}
        shutil.rmtree(root / key)  # only this run's fresh, patched tree and --target-dir
    report = summarize(logs, repeats)
    report["source"] = {
        "revisions": REVISIONS,
        "unmodified_texture_rs_sha256": TEXTURE_SHA,
        "probe_sha256": {
            n: hashlib.sha256((HERE / n).read_bytes()).hexdigest()
            for n in ("lab.rs", "observed.rs", "overlay.metal")
        },
        "air_sha256": hashlib.sha256(shader.read_bytes()).hexdigest(),
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--urls", action="store_true")
    parser.add_argument("--inputs", type=Path)
    parser.add_argument("--cargo-cache", type=Path)
    parser.add_argument("--vulkan", type=Path)
    parser.add_argument("--scratch", type=Path)
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=3)
    args = parser.parse_args()
    if args.urls:
        for k in ("idroid", KEY):
            repo, rev, _ = ARCHIVES[k]
            print(f"{k}.tar.gz https://codeload.github.com/{repo}/tar.gz/{rev}")
        patch = DELTA[KEY][1]
        print(f"{patch} https://api.github.com/repos/tiann/iDroid/contents/{PREFIX}{patch}?ref={HEAD}")
        return
    if not (args.inputs and args.cargo_cache and args.vulkan):
        parser.error("Provide --inputs, --cargo-cache and --vulkan")
    with tempfile.TemporaryDirectory(prefix="allocation-", dir=args.scratch) as name:
        root = Path(name).resolve()
        report = run(
            args.inputs.resolve(), args.cargo_cache.resolve(), args.vulkan.resolve(), root, args.repeats
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
