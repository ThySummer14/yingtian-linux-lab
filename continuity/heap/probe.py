"""Offline source-level probe for iDroid Private heap placement and the Reims size cache."""

import argparse
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from sources import (
    CPP,
    DECODE,
    GUEST,
    HEAD,
    OFFICIAL,
    PLACED,
    PLATFORM,
    RUNTIME,
    WIRE,
    command,
    materialize,
    urls,
)

HERE = Path(__file__).resolve().parent


def extract(text, pattern):
    matches = list(re.finditer(pattern, text, re.MULTILINE | re.DOTALL))
    if len(matches) != 1:
        raise ValueError(f"Expected one source match for {pattern!r}, found {len(matches)}")
    return matches[0].group()


def rust(text, name, method=False):
    ind = "    " if method else ""
    return extract(text, rf"^{ind}(?:pub(?:\(crate\))? )?fn {name}\(.*?^{ind}\}}$")


def host(root):
    tex = (root / RUNTIME / "texture.rs").read_text()
    dev = (root / RUNTIME / "device.rs").read_text()
    unit = extract((root / RUNTIME / "places.rs").read_text(), r"^pub\(crate\) const IMAGE_UNIT: u64 = \d+;$")
    # Follow the actual rt_platform branch for a non-buffer image on a heap.
    rt = (root / PLATFORM).read_text()
    call = extract(rt, r"false => self\.rt\.(?:logical_)?heap_texture_size_and_align\(&d\),")
    guest_query = call.split(".rt.")[1].split("(")[0]
    placed = rust((root / PLACED).read_text(), "placed_image_for_views", True)
    strict_first = placed.index(".heap_texture_size_and_align(&d)?") < placed.index(".take_block(")
    functions = ["heap_fit", "plane_offset", "heap_place"]
    methods = ["heap_texture_size_and_align", "heap_image_requirements", "heap_source"]
    tests = ""
    if guest_query.startswith("logical_"):
        functions += [
            "private_heap_image_needs_own",
            "valid_image_requirements",
            "transient_image_requirements_error",
        ]
        methods += [guest_query, "cached_private_heap_own", "remember_private_heap_own"]
        upstream = tex[tex.index("    fn own_req(") : tex.index("    fn bind_in_block(")]
        tests = "#[cfg(test)] mod upstream { use super::*;\n" + upstream + "\n}"

    runtime = "\n".join(
        [
            unit,
            *(rust(tex, name) for name in functions),
            "impl Core {",
            rust(dev, "memory_type", True),
            rust(dev, "unified_memory", True),
            "}",
            "impl Device {",
            *(rust(tex, name, True) for name in methods),
            "fn guest_size(&self, d: &TextureDescriptor) -> Result<SizeAndAlign, Error> {",
            f"self.{guest_query}(d)",
            "}}",
            tests,
        ]
    )
    (root / "runtime.rs").write_text(runtime)
    shutil.copyfile(HERE / "host.rs", root / "host.rs")
    compile_host = [os.environ.get("RUSTC", "rustc"), "--edition=2021", "host.rs"]
    upstream_names = []
    if tests:
        command(root, [*compile_host, "--test", "-o", "unit"])
        output = command(root, ["./unit", "--test-threads=1"])
        upstream_names = re.findall(r"^test upstream::(\w+) \.\.\. ok$", output, re.MULTILINE)
        if len(upstream_names) != 7:
            raise RuntimeError("Incomplete PR unit-test run")
    command(root, [*compile_host, "-o", "host"])
    rows = {}
    for line in command(root, ["./host"]).splitlines():
        name, strict, guest, route, extra, retry = line.split()
        rows[name] = [strict, guest, route, int(extra), retry]
    if len(rows) != 11 or not strict_first:
        raise RuntimeError("Unexpected host coverage or placed-image query sequence")
    return {
        "rt_size_method": guest_query,
        "source_strict_before_take_block": strict_first,
        "decoder_checks_vulkan_detail": 'contains("rt-refused-vulkan:")'
        in rust((root / DECODE).read_text(), "heap_texture_size_and_align", True),
        "runtime_extract_sha256": hashlib.sha256(runtime.encode()).hexdigest(),
        "upstream_rust_tests_passed": upstream_names,
        "host": rows,
    }


def guest(root):
    tests = (root / GUEST / "tests/serializer_tests.cpp").read_text()
    case = (
        extract(tests, r"^struct SizeAsker \{.*?^\};$")
        + "\n"
        + extract(tests, r"^void test_heap_texture_size_query\(\)\n\{.*?^\}$")
    )
    (root / "case.inc").write_text(case)
    shutil.copyfile(HERE / "guest.cpp", root / "guest.cpp")
    command(
        root,
        [
            "clang++",
            "-std=c++17",
            "-fblocks",
            "-Wl,-dead_strip",
            "-I" + GUEST + "src",
            "-I" + GUEST + "tests",
            "-I" + str(Path(WIRE).parent),
            "guest.cpp",
            *(GUEST + "src/" + name + ".cpp" for name in CPP),
            "-o",
            "serializer",
        ],
    )
    rows = {}
    for line in command(root, ["./serializer"]).splitlines():
        name, first, second, calls = line.split()
        rows[name] = [bool(int(first)), bool(int(second)), int(calls)]
    if set(rows) != {"ok", "refused", "invalid", "no_reply"}:
        raise RuntimeError("Incomplete serializer probe")
    return {"upstream_test_heap_texture_size_query_passed": True, "guest": rows}


def run(inputs, scratch, host_only):
    out = {}
    for tree in materialize(inputs, scratch):
        out[tree.name] = host(tree)
        if not host_only:
            out[tree.name].update(guest(tree))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path, nargs="?")
    parser.add_argument("--urls", action="store_true", help="Print source input names and URLs, then exit")
    parser.add_argument("--host-only", action="store_true", help="Skip the macOS C++ serializer tests")
    args = parser.parse_args()
    if args.urls:
        return urls()
    if not args.inputs:
        parser.error("Specify the offline source directory")
    with tempfile.TemporaryDirectory(prefix="private-heap-") as tmp:
        scratch = Path(tmp).resolve()
        report = {
            "official": OFFICIAL,
            "pr5409": HEAD,
            "scope": "synthetic requirements, no Vulkan device or guest OS",
            "host_columns": [
                "strict",
                "guest_size",
                "route_after_success",
                "extra_requirement_calls",
                "retry",
            ],
            "guest_columns": ["first_ok", "next_ok", "ask_count"],
            "variants": run(args.inputs, scratch, args.host_only),
        }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
