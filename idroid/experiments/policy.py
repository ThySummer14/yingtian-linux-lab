#!/usr/bin/env python3
"""Compile selected pure Java methods unchanged. No Android runtime is emulated."""
import json
import re
import sys
import tempfile
from pathlib import Path

from host import app_sources, checked, compile_classes, java_run
from sources import PINS, OUT, WORK, SRC, blob_id, save


def block(s, head, indent=4):
    # Narrow patterns with fixed indentation. Each input is a pinned snapshot.
    space = " " * indent
    m = re.findall("^" + space + head + r".*?^" + space + r"\}", s, re.M | re.S)
    if len(m) != 1:
        raise ValueError((head, len(m)))
    return m[0] + "\n"


def extract(s, head, tail):
    a = s.index(head)
    b = s.index(tail, a) + len(tail)
    return s[a:b]


def line(s, text):
    return s.count("\n", 0, s.index(text)) + 1 if text in s else None


def java_policy(s, d):
    """Return pinned Java declarations and unmodified policy methods, without Android resources."""
    listed = block(d, r"static Device\[\] listed\(")
    devices = re.search(r"new Device\[\] \{([^}]+)\}", listed)[1]
    assert re.fullmatch("[A-Z0-9_, ]+", devices)
    opts = re.findall(r"^        ([A-Z_]+)\(R\.string\.", block(s, "enum DriverMode "), re.M)
    assert set(opts) == {"AUTO", "TURNIP", "PANVK", "SYSTEM"}
    # Remove only the Android-dependent methods and resource references in adjacent types.
    clauses = [
        "import java.util.*;\n",
        "enum Device {" + devices + ";\n" + listed + "}\n",
        "final class Gpu {\n",
        "    enum DriverMode {" + ",".join(opts) + "}\n",
        block(s, "enum Driver "),
        extract(s, "    enum Probe {", ";") + "\n",
        block(s, r"boolean cpuRendering\(", 8), "    }\n",
        extract(s, "    static final class Attempt {", "\n        }") + "\n",
        block(s, r"String name\(", 8), block(s, r"String mode\(", 8), "    }\n",
    ]
    policy = {
        "attempts_cpu": r"static List<Attempt> attempts\(Device [^\n]*, boolean cpu\)",
        "attempts": r"static List<Attempt> attempts\(Device [^\n]*, boolean appsOnly\)",
        "promoteRemembered": r"static void promoteRemembered\(",
        "orderDrivers": r"static List<Driver> orderDrivers\(",
        "includePanvk": r"static boolean includePanvk\(",
        "formatRecord": r"static String formatRecord\("
    }
    has_preference = "static boolean preferReader(" in s
    cases = ["checkAttempts", "checkDriverOrder"]
    if has_preference:
        policy["preferReader"] = r"static boolean preferReader\("
        cases.append("checkReaderDefault")
    extracted = {k: block(s, h) for k,h in policy.items()}
    clauses.extend(extracted.values())
    return clauses, extracted, cases, has_preference


def policy_version(name, out):
    app, package = app_sources(name)
    test = (SRC / name / "tests/android/GpuDriverTest.java").read_text()
    s = (app / "Gpu.java").read_text()
    d = (app / "Device.java").read_text()
    partial = name == "pr6338"
    host = "" if partial else (SRC / name / "gpu/host/gpu-host.cpp").read_text()
    clauses, extracted, cases, has_preference = java_policy(s, d)
    clauses.append("}\nclass DriverProbe {\n")
    for case in ["checkAttempt"] + cases:
        clauses.append(block(test, "private static void " + case + r"\("))
    clauses.append("public static void main(String[] args) {\n")
    clauses += ["    " + case + "();\n" for case in cases]
    clauses.append(r"""
        List<Device> list = Arrays.asList(Device.listed());
        if (!list.contains(Device.PAD) || !list.contains(Device.MAC)) throw new AssertionError("missing guest");
        List<Gpu.Driver> drivers = Arrays.asList(Gpu.Driver.SYSTEM, Gpu.Driver.PANVK);
        for (Device device : new Device[] {Device.MAC, Device.PAD}) {
            List<Gpu.Driver> fresh = Gpu.orderDrivers(drivers, Gpu.DriverMode.AUTO, false,
                                                      Collections.emptyList(), "test");
            List<Gpu.Attempt> attempts = Gpu.attempts(device, fresh, true, false, false);
            checkAttempt(attempts.get(0), Gpu.Driver.SYSTEM, false, false, Gpu.Probe.YES);
            checkAttempt(attempts.get(1), Gpu.Driver.PANVK, false, false, Gpu.Probe.EXPERIMENTAL);
            List<Gpu.Driver> old = Gpu.orderDrivers(drivers, Gpu.DriverMode.AUTO, false,
                                                     Arrays.asList("panvk","test"), "test");
            if (old.get(0) != Gpu.Driver.PANVK) throw new AssertionError("cached driver");
        }
""")
    if has_preference:
        clauses.append(r"""
        int tried = 0, matched = 0;
        for (String[] identity : new String[][] {
                {"yingtian","unknown"}, {"unknown","M367FC"}, {"YINGTIAN","m367fc"},
                {"other","other"}, {"yingtian-pro","M367FCx"}, {null,null}})
        for (Device guest : new Device[] {Device.MAC, Device.PAD, Device.PHONE})
        for (Gpu.Driver driver : Gpu.Driver.values())
        for (Gpu.Probe probe : Gpu.Probe.values())
        for (boolean small : new boolean[] {true,false})
        for (boolean adapt : new boolean[] {true,false}) {
            boolean result = Gpu.preferReader(guest, new Gpu.Attempt(driver, small, adapt, probe),
                                              identity[0], identity[1]);
            boolean expected = tried < 3 * 3 * Gpu.Driver.values().length * Gpu.Probe.values().length * 4
                    && guest == Device.MAC && driver == Gpu.Driver.SYSTEM && probe == Gpu.Probe.YES
                    && !small && !adapt;
            if (result != expected) throw new AssertionError("matrix row " + tried);
            if (result) matched++;
            tried++;
        }
        if (matched != 3) throw new AssertionError("wrong number of matches");
        System.out.println(tried + " " + matched);
""")
    clauses.append("    }\n}\n")
    path = out / "DriverProbe.java"
    path.write_text("".join(clauses))
    checked(compile_classes(out, [path]), name + " policy compile")
    raw = checked(java_run(out, "DriverProbe"), name + " policy test")
    assert bool(raw) == has_preference
    matrix = list(map(int, raw.split())) if raw else None
    manifest = "" if partial else (SRC / name / "app/AndroidManifest.xml").read_text()
    model = {key: re.search(r'^\s*'+key+r'\("([^"]+)",.*?"(?:iPadOS|macOS)", "([^"]+)", "([^"]+)"',d,re.M).groups()
             for key in ("MAC", "PAD")}
    package_id = re.search(r'\bpackage="([^"]+)"', manifest)
    row = dict(java_package=package, manifest_package=package_id[1] if package_id else None,
               guests=model, device_list_line=line(d, "return new Device[]"),
               gpu_class=str((app / "Gpu.java").relative_to(SRC / name)),
               driver_policy_source_blobs={k: blob_id(v.encode()) for k,v in extracted.items()},
               upstream_test_methods=cases, driver_examples=["fresh=SYSTEM,PANVK", "remembered=PANVK,SYSTEM"],
               has_automatic_reader_rule=has_preference, reader_matrix_total_and_matched=matrix,
               gpu_auto_line=line(s,"static boolean preferReader("),
               host_route_line=line(host,'"--display-route"'))
    print(name, cases, matrix, bool(row["host_route_line"]), flush=True)
    return row


if __name__ == "__main__":
    names = sys.argv[1:] or list(PINS)
    assert set(names) <= set(PINS)
    data = {}
    for name in names:
        with tempfile.TemporaryDirectory(dir=WORK) as d:
            data[name] = policy_version(name, Path(d))
    if set(names) == set(PINS):
        save(OUT / "policy.json", data)
