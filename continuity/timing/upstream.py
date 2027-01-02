"""Stage only reviewed fragments of pinned files. No device, captures, service or network."""

import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from deploy.common import json_text, parse_json, regular, require

from .model import CONTROLS, STREAMS, scenarios

COMMIT = "b74d379072901cfa5f8cdc8b2cf8b9b194696f6a"
PINS = {
    "tests/host/framehinttest.cpp": "a3f69b52b3228b60a951b804621c3434348dbfebcf3746314e2e52d6421d93bc",
    "kernel/iokit.cpp": "527640e2b7945dc67ed151bbe031b0f05bd487cdc033b167d5d6014e5d366cfd",
    "gpu/host/frame_hint.hpp": "5065a5ecc7416a05e83f0eb2d5b9e783e54ce766f402cd582e1aae6b94bcb660",
    "gpu/host/guest_work.hpp": "1110e2be05e72dc488616077a8357fc5d59904434def86d52f639addb880b824",
    "gpu/host/compositor_gpu_work.hpp": "8e27e1a25a5edf59364e12bc192c6e0c803da14739e352d7485097c38a6a2817",
    "gpu/host/gpu-host.cpp": "9c3d5de166857a5bcadbc7673c7e29d5b0e3470c226d0f31e0783ca997523722",
    "gpu/perf/black_rows.py": "61cdcba17ad31704090e03c87db10a43bf7b7e9ff375618c012164a539ea5f6d",
    "gpu/perf/test_black_rows.py": "4a298ad2cbc6fe27448ff4f8a6a29576b4043319ea98c1d98b7ad6c4f9fc862b",
    "gpu/perf/compositor_gpu.py": "4644cbde339991fc3a9aa614e98273dac95abc65bfd39afd5c54c03cdcb7888e",
    "gpu/perf/compositor_phase.py": "27af1549f93d0b228706edda1a66185bdfa068ff6bbbfe330c4c46e5e3624a22",
    "gpu/perf/compositor_work.py": "f29cf8e3efa675ec8bddf5191f4c296421981680475f3c61a920cb9d93ab5d74",
    "gpu/perf/compositor_swap_ids.py": "ababeb58cacecd9f0959434ace5b3ab1a3c4e8d29862968874e0ea3f77bd59f8",
    "gpu/perf/science_groups.py": "3a09e9077f622ded7d6309d188a10bcac51b7a1ce9fd2a5d26773d658504dec4",
    "gpu/perf/stall_windows.py": "218f1895b954dfa160d50ca7559c1fda3f35896ec7f5d45f50760a10f09a149f",
    "gpu/perf/test_compositor_phase.py": "0eba74a2491faf41203948b5892c6b2e97efa492f27c01a5c75134b3e75de6e6",
    "gpu/perf/test_compositor_work.py": "ec66f17cbc752be8ea3e4c7bc928dd198899afa86bd0f6be66a81a87ef3bd049",
}


def sources(root):
    result = {}
    for name, digest in PINS.items():
        path = root / name
        require(regular(path) and path.stat().st_size < 500_000, "Missing S12 input: " + name)
        raw = path.read_bytes()
        require(hashlib.sha256(raw).hexdigest() == digest, "Unexpected S12 input: " + name)
        result[path.name] = raw.decode().splitlines(keepends=True)
    return result


def cursor(files, work, run):
    source = files["iokit.cpp"]
    parts = {
        "composes": source[3461:3466],
        "begin": source[8185:8187],
        "layers": source[8244:8259] + ["            assert(l == 1);\n"] + source[8273:8275],
        "end": source[8306:8310],
        "ticket": files["gpu-host.cpp"][5096:5097],
    }
    for name, rows in parts.items():
        (work / (name + ".inc")).write_text("".join(rows))
    (work / "cursor.cpp").write_bytes(Path(__file__).with_name("cursor.cpp").read_bytes())
    run("clang++", "-std=c++17", "-O2", "-Wall", "-Werror", "cursor.cpp", "-o", "cursor")

    def sent(stream):
        pairs = [line.split() for line in run("./cursor", stream).splitlines()]
        require(all(len(row) == 2 and int(row[1]) == i for i, row in enumerate(pairs, 1)), "Ticket gap")
        return [int(row[0]) for row in pairs]

    return {key: sent(s) for key, s in STREAMS.items()}, {s: sent(s) for s in CONTROLS}


def host(files, work):
    # The smoke tests supply fake self/thread functions. Abort on any unexpected Linux call.
    header = files["frame_hint.hpp"].copy()
    header[102] = ""
    header[242] = "    abort();\n"
    header[582] = "  static int32_t self_tid() { abort(); }\n"
    (work / "frame_hint.hpp").write_text("".join(header))
    for name in ("guest_work.hpp", "compositor_gpu_work.hpp"):
        (work / name).write_text("".join(files[name]))
    fixture = files["framehinttest.cpp"]
    # Fake service, namespace close, the two original tests and their replay helpers only.
    body = "".join(fixture[:164] + fixture[1747:1748] + fixture[2572:2840])
    body = body.replace("../../gpu/host/", "")
    body += """
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    std::string mode(argv[1]);
    if (mode == "--replay-gpu-work") return replay_gpu_work();
    if (mode == "cpu") test_compositor_work();
    else if (mode == "gpu") test_gpu_work();
    else return 2;
    return failures ? 1 : 0;
}
"""
    (work / "hint.cpp").write_text(body)


def python_tests(files, work):
    # Keep only pure analysis functions, the synthetic swap replay and the two suites.
    # No trace loaders, Perfetto, CSV, Android tools, or external Python packages.
    sections = (
        ("stall_windows.py", 19, 19),
        ("stall_windows.py", 58, 59),
        ("compositor_gpu.py", 22, 27),
        ("compositor_gpu.py", 91, 106),
        ("compositor_swap_ids.py", 16, 26),
        ("compositor_phase.py", 20, 34),
        ("compositor_work.py", 18, 31),
        ("science_groups.py", 18, 50),
        ("test_compositor_work.py", 8, 44),
        ("test_compositor_phase.py", 8, None),
        ("black_rows.py", 47, 48),
    )
    code = """import json, subprocess, sys, unittest
from math import atan2, cos, pi, sin
from statistics import mean
"""
    for name, first, last in sections:
        code += "".join(files[name][first - 1 : last]) + "\n"
    code += """
result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]))
if not result.wasSuccessful() or result.skipped:
    raise SystemExit(2)
streams, geometry = json.load(sys.stdin)
ids = {name: replay_ids("./hint", numbers) for name, numbers in streams.items()}
counts = [[pitch, page, sum(matches(points, pitch, page) for _, points in geometry["first_frames"])]
          for pitch, page, _ in geometry["pitch_page_hits"]]
print(json.dumps([result.testsRun, ids, counts]))
"""
    (work / "check.py").write_text(code)


def replay(root, report):
    files = sources(root)
    with tempfile.TemporaryDirectory(prefix="s12-") as temp:
        work = Path(temp)
        env = {"HOME": temp, "TMPDIR": temp, "PATH": os.defpath, "LC_ALL": "C"}

        def run(*cmd, data=""):
            result = subprocess.run(
                cmd, check=False, cwd=work, env=env, input=data, timeout=45, text=True, capture_output=True
            )
            require(result.returncode == 0, "S12 test failed: " + Path(cmd[0]).name)
            return result.stdout

        host(files, work)
        python_tests(files, work)
        run("clang++", "-std=c++17", "-O2", "-Wall", "-Werror", "hint.cpp", "-o", "hint")
        for test in ("cpu", "gpu"):
            rows = run("./hint", test).splitlines()
            require(all(row.startswith("ok ") for row in rows), "Unexpected C++ test output")
            report["assertions"][test] = len(rows)
        streams, report["swap_end_controls"] = cursor(files, work, run)
        for name, numbers in streams.items():
            report["streams"][name]["guest_ids"] = numbers
        data = json_text([streams, report["black_rows"]])
        count, results, hits = parse_json(run(sys.executable, "-I", "-B", "check.py", data=data))
        report["assertions"]["python"] = count
        require(set(results) == set(streams), "Missing swap stream")
        for key, values in results.items():
            report["streams"][key]["host_ticket"] = values
        report["black_rows"]["pitch_page_hits"] = hits
        report["windows_ns"] = {}
        for name, rows, _ in scenarios():
            data = "".join(" ".join(map(str, values)) + "\n" for values in rows)
            out = run("./hint", "--replay-gpu-work", data=data).splitlines()
            require(len(out) == 3, "Incomplete GPU replay")
            report["windows_ns"][name] = list(map(int, out[-1].split()))
    return report
