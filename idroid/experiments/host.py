#!/usr/bin/env python3
"""Run reviewed Java and Python host tests. Does not use ADB or start Android."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from sources import PINS, OUT, WORK, SRC, save

CASES = """MacDesktop ScrollPacing PenState MacKeyMap ExternalTrackpad GpuCacheKey TouchSlots
RimTouch TouchpadScroll PhoneDisplay DuoTurns DuoHingeState KeyboardLease PadFocus PadMotion
ExternalTouch""".split()
JDK = WORK / "tools/java21-mini/bin"


def tool(name):
    return str(JDK / name) if (JDK / name).exists() else shutil.which(name)


def run(cmd, cwd, timeout=60):
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "LANG", "LC_ALL")}
    env.update(HOME=str(cwd), TMPDIR=str(cwd), PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(cmd, cwd=cwd, capture_output=True, env=env, timeout=timeout, text=True)


def java_run(cwd, classname):
    return run([tool("java"), "-ea", "-Xmx160m", "-Djava.io.tmpdir=" + str(cwd),
                "-Duser.home=" + str(cwd), "-cp", str(cwd), classname], cwd)


def compile_classes(cwd, files, cp=None):
    return run([tool("javac"), "-J-Xmx320m", "--release", "8", "-encoding", "UTF-8",
                "-Xlint:-options", "-proc:none", "-classpath", cp or str(cwd), "-d", str(cwd),
                *map(str, files)], cwd)


def app_sources(name):
    paths = list((SRC / name).glob("app/src/dev/*/*/Device.java"))
    assert len(paths) == 1
    package = re.search(r"^package ([a-z0-9_.]+);", paths[0].read_text(), re.M)[1]
    return paths[0].parent, package


def checked(result, label):
    if result.returncode:
        print(label, result.stdout[:600], result.stderr[:1700], flush=True)
        raise RuntimeError(label)
    return result.stdout.strip()


def java_tests(name, temp):
    app, package = app_sources(name)
    root = SRC / name
    files, classes = [], []
    for case in CASES:
        path = root / "tests/android" / (case + "Test.java")
        if not path.is_file():
            continue
        source = "FocusGate" if case == "PadFocus" else case
        assert (app / (source + ".java")).is_file(), (name, case)
        files.extend([app / (source + ".java"), path])
        classes.append(case + "Test")
    if "BootStats." in (app / "PhoneDisplay.java").read_text():
        files.append(app / "BootStats.java")
    special = root / "tests/host/MacKeyMapCharTest.java"
    if special.is_file():
        files.append(special)
        classes.append("MacKeyMapCharTest")
    checked(compile_classes(temp, files), name + " compile")
    for cls in classes:
        checked(java_run(temp, package + "." + cls), name + ":" + cls)
    return classes


PYRUNNER = r'''
import io, json, sys, unittest, importlib, math
sys.path.insert(0, sys.argv[1])
def items(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from items(test)
        else:
            yield test

suite=unittest.TestSuite()
for module in sys.argv[2:]:
    sub=unittest.defaultTestLoader.loadTestsFromModule(importlib.import_module(module))
    for case in items(sub):
        if case.id().endswith(".test_unreadable_file"):
            continue
        suite.addTest(case)
ids=[test.id() for test in items(suite)]
result=unittest.TextTestRunner(verbosity=1).run(suite)
assert result.wasSuccessful() and result.testsRun == len(ids) and not result.skipped
from present import frames

# Synthetic trace. Same panel mode, different number of distinct ready buffers.
p = 8_333_333
def stamp(i, repeat):
    t = (i+2)*p
    r = (i - i%repeat + 1)*p
    return f"{r-100} {t} {r}\n"

def window(a,b,repeat):
    return [str(p)+"\n"]+[stamp(i,repeat) for i in range(a,b)]+["0 0 0\n","2 9223372036854775807 1\n"]

summary=[]
for repeat in (1,2,4):
    trace = window(0,81,repeat)+window(50,121,repeat)
    period, times = frames(trace)
    assert period == p and len(times)==120//repeat+1
    hz=(len(times)-1)*1e9/(times[-1]-times[0])
    assert math.isclose(hz,120/repeat,abs_tol=1e-4)
    summary.append([repeat,len(times),round(hz,3)])
for bad in (window(0,12,1)+window(40,65,1),window(0,12,1)+["16666667\n"]):
    try: frames(bad)
    except ValueError: pass
    else: raise AssertionError("mixed or incomplete data must be rejected")
print(json.dumps(dict(upstream=ids,synthetic=summary,rejected=["disjoint","changed_period"])))
'''


def python_tests(name, temp):
    folder = SRC / name / "gpu/perf"
    modules = [m for m in ("test_present", "test_gaps") if (folder / (m + ".py")).exists()]
    raw = run([sys.executable, "-I", "-B", "-c", PYRUNNER, str(folder), *modules], temp)
    return json.loads(checked(raw, name + " Python"))


def test(name):
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        folder = Path(d)
        data = python_tests(name, folder)
        data["java"] = java_tests(name, folder)
        print(name, "java", len(data["java"]), "python", len(data["upstream"]), "synthetic", data["synthetic"], flush=True)
        return data


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("names", nargs="*")
    names = p.parse_args().names or list(PINS)
    assert set(names) <= set(PINS)
    results = {}
    for name in names:
        try:
            results[name] = test(name)
        except (RuntimeError, AssertionError) as err:
            print("issue", name, err, flush=True)
    if len(results) != len(names):
        sys.exit(1)
    if set(names) == set(PINS):
        save(OUT / "host.json", dict(python=sys.version.split()[0],
                                    compiler=checked(run([tool("javac"), "-version"], WORK), "javac"),
                                    results=results))
