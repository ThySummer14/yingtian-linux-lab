#!/usr/bin/env python3
"""Run fwprep's pure mode-list calculation and its startup model, with no firmware."""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from sources import OUT, PINS, WORK, SRC, blob_id, save

HEADER = '''package probe
import ("math"; "sort"; "testing"; "encoding/json")
'''
PROBE = r'''
func TestPanelMatrix(t *testing.T) {
    for _, panel := range [][3]uint32{
        {3408,2272,320}, {2272,3408,320}, {3408,2272,308}, {2560,1706,320},
        {3000,2000,320}, {2560,1600,227}, {1920,1080,160},
    } {
        w,h,ppi := panel[0],panel[1],panel[2]
        modes := macScaleResolutions(w,h)
        target := macTargetDefaultPPMM(ppi)/2 * float64(w)/float64(ppi)*25.4
        best := math.Inf(1)
        var nativeCount int
        var closest [][4]uint32
        for _, r := range modes {
            if r[0]==w && r[1]==h { nativeCount++ }
            for _, scale := range []uint32{1,2} {
                distance := math.Abs(float64(r[0]/scale) - target)
                if distance < best-1e-6 {
                    best = distance
                    closest = nil
                }
                if math.Abs(distance-best)<1e-6 {
                    closest = append(closest,[4]uint32{r[0]/scale,r[1]/scale,r[0],r[1]})
                }
            }
        }
        if len(closest)==0 || nativeCount>1 {t.Fatal("missing or duplicated mode")}
        raw, err := json.Marshal(map[string]any{"panel":panel,"target_width":target,
                   "native_entries":nativeCount,"candidates":modes, "closest":closest})
        if err != nil { t.Fatal(err) }
        t.Logf("SIMULATION %s", raw)
    }
}
'''


def code(corpus, name):
    m = re.search("^func " + name + r"\(.*?^}", corpus, re.M|re.S)
    return m[0] if m else None


def run(go, env, name, source, test):
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        path = Path(d)
        env = dict(env, HOME=d, TMPDIR=d)
        (path / "panel_test.go").write_text("\n\n".join([HEADER,source,test,PROBE]))
        cmd = [go, "test", "-count=1", "-v", "-run", "^Test(MacDisplayOverrideStartupDefault|PanelMatrix)$",
               "panel_test.go"]
        p = subprocess.run(cmd, cwd=path, env=env, text=True, capture_output=True, timeout=180)
        if p.returncode:
            raise RuntimeError(name + "\n" + p.stdout[:1300] + p.stderr[:600])
        assert "--- PASS: TestMacDisplayOverrideStartupDefault" in p.stdout
        rows = [json.loads(x.split("SIMULATION ")[1]) for x in p.stdout.splitlines() if "SIMULATION " in x]
        assert len(rows) == 7
        print(name, "3408x2272", rows[0]["native_entries"], rows[0]["closest"], flush=True)
        return rows


def main():
    tools = WORK / "tools/go/bin/go"
    go = str(tools) if tools.exists() else shutil.which("go")
    env = dict(PATH=os.environ["PATH"], GOCACHE=str(WORK / "go-build"),
               GOPATH=str(WORK / "gopath"), GOTOOLCHAIN="local", GOENV="off",
               GOMAXPROCS="4", CGO_ENABLED="0", GOPROXY="off", GOWORK="off")
    data = {}
    functions, tests = {}, {}
    for name in list(PINS) + ["pr6281", "pr6342"]:
        root = SRC / name / "tools/fwprep"
        mac = (root / "macos.go").read_text()
        test = code((root / "launchd_test.go").read_text(), "TestMacDisplayOverrideStartupDefault")
        pieces = [code(mac, func) for func in ("macTargetDefaultPPMM", "macScaleResolutions")]
        item = {"has_linear_pref_function": bool(code(mac, "ensureMacLinearWindowServerSurfaces")),
                "has_pure_functions_and_test": bool(all(pieces) and test)}
        data[name] = item
        if item["has_pure_functions_and_test"]:
            functions[name] = "\n".join(pieces)
            tests[name] = test
            item["function_blob"] = blob_id(functions[name].encode())
            item["upstream_test_passed"] = True
            item["simulation"] = run(go, env, name, functions[name], test)
    # Keep the official startup cases but run the tablet fork's complete pair of pure functions.
    control = run(go, env, "base tests / tablet functions", functions["tesla"], tests["base"])
    assert control == data["tesla"]["simulation"]
    for k in ("base","fold1536","fold1511","tesla"):
        assert data[k]["simulation"][4:] == control[4:]
    version = subprocess.run([go,"version"],cwd=WORK,env=dict(env,HOME=str(WORK)),capture_output=True,
                             text=True,check=True).stdout.strip()
    save(OUT / "scales.json", dict(toolchain=version, results=data, official_test_with_tablet_functions=True,
                                    hardware_test=False))


if __name__ == "__main__":
    main()
