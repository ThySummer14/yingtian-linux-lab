"""Replay pinned iDroid display policy and the --display-route option in isolation."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

# Repository, commit, SHA-256 of Gpu.java and gpu-host.cpp. No upstream builds or apps.
PINS = {
    "pr6056": (
        "tiann",
        "ee27e1bb11ac56e15b1d0dc178301b3812f79c21",
        "3b5b4010565c122920e5ea03782075efbc80691fd38692109f9af554224c690c",
        "084d07090b7ed78f30c1c94a653675135ad583378c182090b7dc543b716d2785",
    ),
    "release": (
        "tiann",
        "416b5ad430f1c04372f9f898c2e93a744d14bb53",
        "684ea538947fe99d95a64f4a7790a036f83a0a9daf106ee430fdead1f399b057",
        "9b317111ef72b1a52d8b33b25928f1066ef27e8063c2f2b6f8512e72adc7c62e",
    ),
    "pr6338": (
        "TeslaZY",
        "15dae1f757c5991162aa1a9c15cf6adc305ede4d",
        "688e4c06b61bc4488cc2ead010ef862e986bfc966fc840ef999018f99c51331f",
        "9b317111ef72b1a52d8b33b25928f1066ef27e8063c2f2b6f8512e72adc7c62e",
    ),
    "tablet": (
        "TeslaZY",
        "31e3dabffc3c66d01e780ddb2f755d787cf554b0",
        "f9458c453b3da757968a5dfa1efd70659687e33d80f3033e0c9b60a011d8acdd",
        "a5f85ab0f8bc6f55721b9826662079bfae18cdd96d9b79fa37061b7ffb15b809",
    ),
}
FILES = ("app/src/dev/idroid/panel/Gpu.java", "gpu/host/gpu-host.cpp")
# Device, model, guest, driver, small, adapter, probe.
CASES = {
    "mac": "yingtian M367FC MAC SYSTEM false false YES",
    "codename": "YINGTIAN other MAC SYSTEM false false YES",
    "model": "other m367fc MAC SYSTEM false false YES",
    "other": "other other MAC SYSTEM false false YES",
    "ipad": "yingtian M367FC PAD SYSTEM false false YES",
    "panvk": "yingtian M367FC MAC PANVK false false YES",
    "turnip": "yingtian M367FC MAC TURNIP false false YES",
    "adapter": "yingtian M367FC MAC SYSTEM false true YES",
    "small": "yingtian M367FC MAC SYSTEM true false YES",
    "apps": "yingtian M367FC MAC SYSTEM false false APPS",
    "services": "yingtian M367FC MAC SYSTEM false false SERVICES",
    "experimental": "yingtian M367FC MAC SYSTEM false false EXPERIMENTAL",
}
FLAG = "--display-route"
OVERRIDES = {
    "": None,
    f"{FLAG} auto": "auto",
    f"{FLAG} reader": "reader",
    f"{FLAG} auto {FLAG} reader": "reader",
    f"{FLAG} reader {FLAG} auto": "auto",
    f"{FLAG} ahb": "error",
    FLAG: "error",
}


def source_files(name, sources):
    owner, commit, *hashes = PINS[name]
    for path, digest in zip(FILES, hashes):
        if sources:
            data = (sources / name / Path(path).name).read_bytes()
        else:
            url = f"https://api.github.com/repos/{owner}/iDroid/contents/{path}?ref={commit}"
            with urlopen(Request(url, headers={"Accept": "application/vnd.github.raw+json"}), timeout=30) as r:
                data = r.read(400_000)
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"Unexpected source for {name}/{path}")
        yield data.decode("utf-8")


def java_test(src):
    # Keep the exact condition, model/guest selection and argument order.
    method = ""
    if "static boolean preferReader(" in src:
        start = src.index("static boolean preferReader(")
        method = src[start : src.index("\n    }", start) + 6]
    start = src.index("\n", src.index("IDROID_VISION_MONO=1"))
    flags = src[start : src.index(";", src.index("cmd.addAll(hostFlags(home))", start)) + 1]
    return (
        """
import java.util.*;
class Route {
    enum Driver { SYSTEM, PANVK, TURNIP }
    enum Device { MAC, PAD }
    enum Probe { YES, APPS, SERVICES, EXPERIMENTAL }
    record Attempt(Driver driver, boolean small, boolean adapt, Probe probe) {}
    static class android { static class os { static class Build { static String DEVICE, MODEL; } } }
    static List<String> hostFlags(List<String> flags) { return flags; }
    """
        + method
        + """
    public static void main(String[] args) {
        var input = new Scanner(System.in);
        while (input.hasNextLine()) {
            String[] t = input.nextLine().split(" ");
            android.os.Build.DEVICE = t[0];
            android.os.Build.MODEL = t[1];
            Device device = Device.valueOf(t[2]);
            Attempt a = new Attempt(Driver.valueOf(t[3]), Boolean.parseBoolean(t[4]),
                                    Boolean.parseBoolean(t[5]), Probe.valueOf(t[6]));
            var home = Arrays.asList(t).subList(7, t.length);
            var cmd = new ArrayList<String>();
            """
        + flags
        + """
            System.out.println(String.join(" ", cmd));
        }
    }
}
"""
    )


def host_test(src):
    # Retain the upstream loop and route branch, omitting every unrelated option.
    main = src[src.index("int main(int argc, char** argv) {") :]
    route = main[main.index('if (!strcmp(argv[arg], "--display-route"))') :]
    branch = route[: route.index("} else if") + 1]

    def line(prefix):
        return next(s for s in main.splitlines() if s.strip().startswith(prefix))

    return "\n".join(
        [
            "#include <cstdio>",
            "#include <cstring>",
            "int main(int argc, char** argv) {",
            line("int arg = "),
            line("bool reader_only = "),
            line("for (; arg < argc"),
            branch,
            "else return 3;",
            "}",
            'puts(reader_only ? "reader" : "auto");',
            "}",
        ]
    )


def replay(name, sources, work):
    def run(*cmd, stdin=None, check=True):
        env = {
            "PATH": os.environ["PATH"],
            "HOME": str(work),
            "TMPDIR": str(work),
            "CLANG_MODULE_CACHE_PATH": str(work / "modules"),
        }
        result = subprocess.run(
            cmd, check=False, input=stdin, text=True, capture_output=True, timeout=45, cwd=work, env=env
        )
        if check and result.returncode:
            raise SystemExit(f"{name}/{cmd[0]} failed\n{result.stderr}")
        return result

    java, cpp = source_files(name, sources)
    (work / "Route.java").write_text(java_test(java), encoding="utf-8")
    (work / "host.cpp").write_text(host_test(cpp), encoding="utf-8")
    run("javac", "-J-XX:-UsePerfData", "-proc:none", "Route.java")
    run("c++", "-std=c++17", "-Werror", "-Wall", "host.cpp", "-o", "host")
    rows = [(case, flags) for case in CASES for flags in OVERRIDES]
    stdin = "".join(f"{CASES[case]} {flags}\n" for case, flags in rows)
    output = run("java", "-XX:-UsePerfData", "-cp", ".", "Route", stdin=stdin).stdout.splitlines()
    if len(output) != len(rows):
        raise SystemExit(f"Incomplete Java output for {name}")
    decisions = {}
    for args in sorted(set(output)):
        result = run("./host", *args.split(), check=False)
        if result.returncode not in (0, 2):
            raise SystemExit(f"Unexpected parser exit for {name}")
        decisions[args] = "error" if result.returncode == 2 else result.stdout.strip()
    defaults = []
    for (case, flags), args in zip(rows, output):
        prefer = name in ("pr6338", "tablet") and case in ("mac", "codename", "model")
        expected = OVERRIDES[flags] or ("reader" if prefer else "auto")
        if decisions[args] != expected:
            raise SystemExit(f"Unexpected result for {name}/{case}/{flags}")
        if not flags and decisions[args] == "reader":
            defaults.append(case)
    return {"commit": PINS[name][1], "checks": len(rows), "reader_defaults": defaults}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--sources", type=Path, help="local directory with two pinned files per revision")
    source.add_argument("--fetch", action="store_true", help="read eight public source files via GitHub")
    args = parser.parse_args()
    report = {"cases": list(CASES), "overrides": OVERRIDES, "results": {}}
    for name in PINS:
        with tempfile.TemporaryDirectory(prefix="route-") as directory:
            report["results"][name] = replay(name, args.sources, Path(directory))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
