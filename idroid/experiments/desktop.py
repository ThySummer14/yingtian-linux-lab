#!/usr/bin/env python3
"""Exercise each real MacDesktop.java, independent of the Android display service."""
import json
import re
import sys
import tempfile
from pathlib import Path

from host import compile_classes, checked, java_run
from sources import OUT, WORK, SRC, PINS, save

PROGRAM = """
import java.util.Arrays;
final class PanelProbe {
    public static void main(String[] args) {
        System.out.println(Arrays.toString(MacDesktop.resolveLocalGeometry(0, 3408, 2272, 320)));
        System.out.println(Arrays.toString(MacDesktop.resolveLocalGeometry(1920, 3408, 2272, 320)));
"""
IDLE = """
        MacDesktop.RefreshDemand d = new MacDesktop.RefreshDemand();
        d.sample(0, 0);
        d.sample(1749, 20);
        int early = d.vote(120, false);
        d.sample(1750, 20);
        int idle = d.vote(120, false);
        int external = d.vote(120, true);
        int lower = d.vote(30, false);
        d.input(1751);
        int touch = d.vote(120, false);
        d.sample(3751, 21);
        int rest = d.vote(120, false);
        d.sample(4751, 59);
        int motion = d.vote(120, false);
        System.out.println(Arrays.toString(new int[] {early, idle, external, lower, touch, rest, motion}));
"""


def check(name):
    src, = (SRC / name).glob("app/src/dev/*/*/MacDesktop.java")
    code = src.read_text()
    package = re.search(r"^package ([a-z.0-9_]+);", code, re.M)[1]
    native = re.search(r"static final int (LOCAL_NATIVE(?:_CAP)?) = -1;", code)
    activity = "class RefreshDemand " in code
    s = "package " + package + ";\n" + PROGRAM
    if native:
        s += "System.out.println(Arrays.toString(MacDesktop.resolveLocalGeometry(MacDesktop." + native[1]
        s += ", 3408, 2272, 320)));\n"
    if activity:
        s += IDLE
    s += "    }\n}\n"
    with tempfile.TemporaryDirectory(dir=WORK) as scratch:
        folder = Path(scratch)
        target = folder / "PanelProbe.java"
        target.write_text(s)
        checked(compile_classes(folder, [src, target]), name + " geometry compile")
        rows = checked(java_run(folder, package + ".PanelProbe"), name + " geometry").splitlines()
    values = [json.loads(x) for x in rows]
    result = dict(auto=values.pop(0), width1920=values.pop(0), native=values.pop(0) if native else None,
                  refresh_votes=values.pop(0) if activity else None)
    assert not values
    print(name, result, flush=True)
    return result


if __name__ == "__main__":
    names = list(PINS) + ["pr6281", "pr6339", "pr6342"]
    chosen = sys.argv[1:] or names
    assert set(chosen) <= set(names)
    data = {k: check(k) for k in chosen}
    if set(chosen) == set(names):
        save(OUT / "desktop.json", dict(input_width_height_dpi=[3408,2272,320],
             vote_sequence=["1749ms","1750ms","external","cap30","input","idle_again","38_frames_in_1s"],
             results=data, hardware_test=False))
