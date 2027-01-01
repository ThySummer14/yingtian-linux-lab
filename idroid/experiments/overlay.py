#!/usr/bin/env python3
"""Exercise the public 1536 FPS labels with synthetic counters, separately from hardware."""
import json
import tempfile
from pathlib import Path

from host import app_sources, checked, compile_classes, java_run
from policy import block, line
from sources import OUT, WORK, SRC, save

HARNESS = r"""
    static final long SEC = 1000000000L;
    static void check(boolean ok) { if (!ok) throw new AssertionError(); }
    public static void main(String[] args) {
        // The first four fields identify a consistent capture period on the same panel.
        long[] start = {17, 21, 0, 1, 0, 0, 0};
        long[] end = {17, 21, 0, 1, 120, 60, 0};
        String a = CadenceRates.line(start, end, SEC, true);
        Sample s = Sample.compute(0,120,0,0,SEC,true,null,"system");
        String b = formatFirstLine(s, 120);
        check(a.equals("Begin 120 | Glass 60 fps"));
        check(b.contains("Deliv 120 fps") && b.contains("Mode 120 Hz"));
        System.out.println(a);
        System.out.println(b);
        long[] missing = end.clone();
        missing[6]++;
        check(CadenceRates.line(start, missing, SEC, true).contains("Glass --"));
        long[] zero = end.clone();
        zero[5]=0;
        check(CadenceRates.line(start, zero, SEC, true).contains("Glass --"));
        for(int i=0;i<4;++i){
            long[] other = end.clone();
            other[i]++;
            check(CadenceRates.line(start, other, SEC, true) == null);
        }
        check(CadenceRates.line(start, null, SEC, true) == null);
        check(CadenceRates.line(start, end, 0L, true) == null);
        check(CadenceRates.line(end, start, SEC, true) == null);
        Sample mixed = Sample.compute(0,90,0,30,SEC,true,null,"system");
        check(mixed.mixed && mixed.primaryFps==90 && mixed.secondaryFps==30);
        check(!Sample.compute(12,10,0,0,SEC,true,null,null).valid);
    }
}
"""


def main():
    folder, package = app_sources("fold1536")
    text = (folder / "PerformanceOverlay.java").read_text()
    kernel = (folder / "Kernel.java").read_text()
    cadence = (folder / "DuoCadence.java").read_text()
    settings = (folder / "SettingsActivity.java").read_text()
    native = (SRC / "fold1536/app/jni/display.c").read_text()
    conditions = [
        (kernel, "Kernel.java", "DuoCadence trial = device == Device.DUO &&"),
        (kernel, "Kernel.java", "cadenceFile = device == Device.DUO ? DuoCadence.prepare(home, trial) : null;"),
        (settings, "SettingsActivity.java", "if (current == Device.DUO && Build.VERSION.SDK_INT >= 33) {\n            DuoCadence choice"),
        (cadence, "DuoCadence.java", "DisplayLink.beginCadence(path,"),
        (native, "app/jni/display.c", "if (!cd_page || !cd_read(&cd_page->kernel_hz))"),
        (text, "PerformanceOverlay.java", "CadenceRates.line(counts, next,"),
        (text, "PerformanceOverlay.java", "renderSample(s, state, hardware ? rates : null)"),
    ]
    positions = [[file, line(s, marker)] for s, file, marker in conditions]
    assert all(n for _, n in positions)
    assert sum(f.read_text().count("DuoCadence.prepare(") for f in folder.glob("*.java")) == 1
    assert sum(f.read_text().count("DisplayLink.beginCadence(") for f in folder.glob("*.java")) == 2
    assert native.count("cd_page = ") == 1
    java = f"package {package};\nimport java.util.Locale;\nfinal class OverlayCheck {{\n"
    java += block(text, "static final class Sample ")
    java += block(text, r"static String formatMode\(")
    java += block(text, r"static String formatFirstLine\(")
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        here = Path(d)
        path = here / "OverlayCheck.java"
        path.write_text(java + HARNESS)
        checked(compile_classes(here,[path, folder / "CadenceRates.java"]), "overlay compile")
        raw = checked(java_run(here, package + ".OverlayCheck"), "overlay tests")
    print(raw)
    save(OUT / "overlay.json", dict(source="fold1536", static_checks=positions,
                                    synthetic=True, labels=raw.splitlines(), device_measurement=False))


if __name__ == "__main__":
    main()
