"""Run checked metal2vulkan tests with Mesa's CPU ICD and isolated build inputs."""

import hashlib
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from continuity.allocation.build import PREFIX, env_for, prepare
from continuity.heap.sources import checked, read_archive
from deploy.common import file_sha, read_json, require

HERE = Path(__file__).resolve().parent
PR = "c3b5af027210f4c0a579426b639aa06bdd161264"
PATCH = "Runtime-keep-a-transient-image-s-memory-for-the-next.patch"
PATCH_SHA = "b7b06bd05026b71f4a9319c398d8acc66bb50cc5cb310699e7912981156833fb"
AIR_SHA = "da23c654e66ca66e254a65d11e943030ee31575d80ce1dfc0bd70354309fd105"
TEXTURE = {
    "v0.15.2": "c7bb62540bebe1c4bdd6cbc258a6432b40bcb6502748d986288afa15339634c6",
    "pr6441": "8150785fab90d510c3250aebd0a01818c8b7e90d269eb20f7af80dbd28b70d63",
}
DEVICE = "tests::memoryless::on_device::"
FETCH = DEVICE + "transient_memoryless_fetches_in_place_and_falls_back_past_bound_or_without_own_inputs"
MSAA = DEVICE + "multisample_resolve_discards_memoryless_source_and_survives_interruption"
UPSTREAM = (
    "memory::transient_memory_tests::a_transient_image_takes_the_shortest_kept_memory_that_holds_it",
    DEVICE + "a_memoryless_texture_takes_the_memory_of_the_one_before_it",
    DEVICE + "a_call_frees_the_memory_kept_for_the_next_memoryless_texture",
)


def build(root, src, version):
    runtime = src / "crates/metal2vulkan-runtime/src"
    require(file_sha(runtime / "texture.rs") == TEXTURE[version], "纹理代码版本不符。")
    # Add independent tests to the device-test module. Do not edit the runtime or upstream assertions.
    path = runtime / "tests/memoryless.rs"
    text = path.read_text(encoding="utf-8")
    marker = "mod on_device {"
    require(text.count(marker) == 1, "上游测试入口不符。")
    test = "fn " + FETCH.rsplit("::", 1)[1] + "() {"
    require(text.count(test) == 1, "缺少上游回读测试。")
    air = text.split(test, 1)[1].partition('r#"')[2].partition('"#,')[0]
    path.with_name("fetch.air").write_bytes(checked(air.encode(), AIR_SHA, "AIR"))
    lab = "".join((HERE / name).read_text(encoding="utf-8") for name in ("lab.rs", "pixels.rs"))
    path.write_text(text.replace(marker, marker + "\n" + lab), encoding="utf-8")
    env = env_for(root)
    env["RUSTFLAGS"] += " --cfg m2v_cpu_icd --check-cfg=cfg(lab_pool) -Zuse-sync-unwind=yes"
    if version == "pr6441":
        env["RUSTFLAGS"] += " --cfg lab_pool"
    cmd = [
        "cargo",
        "test",
        "--offline",
        "--locked",
        "--no-run",
        "-j2",
        "--message-format=json",
        "--target-dir",
        str(root / "target"),
        "--manifest-path",
        str(src / "Cargo.toml"),
        "-p",
        "metal2vulkan-runtime",
        "--lib",
    ]
    output = subprocess.check_output(cmd, env=env, cwd=root, timeout=900)
    artifacts = [json.loads(line) for line in output.splitlines()]
    binaries = [Path(a["executable"]) for a in artifacts if a.get("executable")]
    require(len(binaries) == 1, "没有找到唯一的 runtime 测试程序。")
    return binaries[0]


def parse(output, pooled):
    require("each image needs its own" not in output, "上游测试跳过了复用。")
    rows = re.findall(r"LAB panel (\d+) (\d+) (\d+) (\d+) (\d+)", output)
    routes = re.findall(r"LAB route (\d) (\d) (\d) (\d) (\d) (\d)", output)
    require(len(routes) == 1, "图像读取路径记录缺失。")
    result = {
        "panel": [list(map(int, row)) for row in rows],
        "route": list(map(int, routes[0])),
        "multisample_resolve": "passed",
    }
    if pooled:
        lifetimes = re.findall(r"LAB lifetime (\d+) (\d+) (\d+) (\d+)", output)
        require(len(lifetimes) == 1, "缺少内存回收记录。")
        result["lifetime"] = list(map(int, lifetimes[0]))
        matches = re.findall(r"transient memory: llvmpipe [^\n]+: kept (true|false): (\d+) allocations", output)
        require([key for key, _ in matches] == ["true", "false"], "上游两组对照不完整。")
        result["upstream_1170x2532"] = [int(n) for _, n in matches]
    return result


def readbacks(output):
    """Check the returned bytes independently of the assertions in the Rust fixture."""
    rows = iter(line.split("LAB pixels ", 1)[1] for line in output.splitlines() if "LAB pixels " in line)
    digest = hashlib.sha256()
    groups = []
    for simulate, capped in ((0, 0), (1, 0), (1, 1)):
        frames = pixels = fallbacks = 0
        for slot in (1, 4):
            for shader_read in (0, 1):
                for n in (1, 3, 2):
                    row = next(rows, "").split()
                    control = [simulate, capped, slot, shader_read, n, simulate, int(capped and slot == 4)]
                    require(len(row) == 8 and row[:7] == list(map(str, control)), "独立回读场景不完整。")
                    raw = bytes.fromhex(row[7])
                    require(raw == struct.pack("<4I", n, 2 * n, 3 * n, 4 * n) * 64, "RGBA 回读错误。")
                    digest.update(raw)
                    frames += 1
                    pixels += len(raw) // 16
                    fallbacks += int(row[6])
        groups.append([simulate, capped, frames, pixels, fallbacks])
    require(next(rows, None) is None, "独立回读记录重复。")
    return {"groups": groups, "rgba32uint_sha256": digest.hexdigest()}


def exercise(root, src, exe, vk, pooled):
    env = {
        **env_for(root),
        "DYLD_LIBRARY_PATH": str(vk),
        "VK_DRIVER_FILES": str(vk / "lvp_icd.json"),
        "VK_LAYER_PATH": str(vk / "layers"),
        "LP_NUM_THREADS": "2",
        "MESA_SHADER_CACHE_DISABLE": "true",
    }

    def run(names):
        args = [exe, "--nocapture", "--test-threads=1", "--exact", *names]
        return subprocess.run(args, check=False, env=env, cwd=src, timeout=120, text=True, capture_output=True)

    names = [MSAA, DEVICE + "lab_input_route", DEVICE + "lab_panel_sizes", DEVICE + "lab_pixels"]
    if pooled:
        names.extend([DEVICE + "lab_pool_lifetime", *UPSTREAM])
    proc = run(names)
    require(
        proc.returncode == 0
        and f"ok. {len(names)} passed; 0 failed; 0 ignored;" in proc.stdout
        and "llvmpipe (" in proc.stdout
        and all("test " + name + " ... " in proc.stdout for name in names),
        "没有完整跑通指定的 CPU Vulkan 测试。",
    )
    data = parse(proc.stdout, pooled)
    data["pixel_control"] = readbacks(proc.stdout)
    # Separate negative observation. Fail closed if the assertion changes or the test starts passing.
    observation = run([FETCH])
    require(
        observation.returncode == 101
        and "0 passed; 1 failed;" in observation.stdout
        and "panicked at crates/metal2vulkan-runtime/src/tests/memoryless.rs:" in observation.stderr
        and ": ineligible device must stay pooled" in observation.stderr,
        "附加回读测试的结果变化，需重新判断失败位置。",
    )
    data["fetch"] = "failed_before_readback"
    return data


def run(inputs, cargo, vk, scratch):
    require(sys.version_info >= (3, 12), "重建源码需要 Python 3.12 或以上版本。")
    require(shutil.which("llvm-as"), "附加测试需要 PATH 中的 llvm-as。")
    require(read_json(vk / "lvp_icd.json")["ICD"]["library_path"] == "./libvulkan_lvp.dylib", "需要 Lavapipe。")
    repo = read_archive(inputs, "idroid")
    names = repo[PREFIX + "series"].decode().splitlines()
    require(len(names) == 128, "正式版补丁数不符。")
    official = [repo[PREFIX + name] for name in names]
    patch = checked((inputs / PATCH).read_bytes(), PATCH_SHA, PATCH)
    results = {}
    with tempfile.TemporaryDirectory(dir=scratch) as tmp:
        root = Path(tmp).resolve()
        for child in ("home", "tmp"):
            (root / child).mkdir()
        for part in ("cache", "index"):
            shutil.copytree(cargo / "registry" / part, root / "cargo/registry" / part)
        for version in TEXTURE:
            pooled = version == "pr6441"
            src = prepare(inputs, root, version, official + ([patch] if pooled else []))
            exe = build(root, src, version)
            results[version] = exercise(root, src, exe, vk.resolve(), pooled)
            shutil.rmtree(src.parent)
    return results
