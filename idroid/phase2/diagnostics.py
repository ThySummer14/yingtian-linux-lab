# SPDX-License-Identifier: GPL-3.0-or-later
"""Feed the actual init logs to the offline parser. Export only structured allowlisted fields."""
from lab import *
from diagnose import analyze

def main():
    run([sys.executable,"-B",HERE/"test_diagnose.py"],log="parser-tests")
    observations={}
    for d in ["host","lavapipe","swiftshader"]:
        for n in NAMES:
            for mode in ["full","small"]:
                name=f"avd-{d}-{n}-{mode}"
                raw=(W/"log"/(name+".txt")).read_text()
                rec=analyze(raw)
                assert rec["status"]==("floor" if d=="swiftshader" else "ready")
                if d=="swiftshader":assert "shaderInt64" in rec["missing_hints"]
                observations[name]=rec
    for d in ["molten","swift"]:
        for n in NAMES:
            name=f"sample-{d}-{n}"
            raw=(W/"log"/(name+".txt")).read_text()
            rec=analyze(raw)
            assert rec["status"]=="floor"
            observations[name]=rec
    for g in ["mac","pad"]:
        name=f"ui-{g}-swiftshader-8192-checked"
        rec=analyze((W/"log"/(name+".txt")).read_text())
        assert rec["status"]=="floor"
        observations[name]=rec
    save(REPORTS/"diagnostics.json",observations)
    print(len(observations),"lab logs checked")
if __name__=="__main__":main()
