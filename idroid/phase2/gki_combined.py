# SPDX-License-Identifier: GPL-3.0-or-later
"""Replay the entire host suite with the two portable test fixtures and the two t15 patches."""
from gki_ext import *
from compat import candidate_source

def check(repeat=False):
    threads=json.loads((REPORTS/"thread-stack.json").read_text())
    arena=json.loads((REPORTS/"arena.json").read_text())
    assert set(threads["results"])==set(arena["results"])=={"4","16"}
    result=dict(inode_bytes=256,filesystem="ext4",data_local_tmp="ext4",network=False,disks=0,
                fixture_mib=64,images={},results={},patches={},drivers_changed=False)
    with tempfile.TemporaryDirectory(dir=W/"tmp") as folder:
        fs=blank(Path(folder))
        for k in ((4,) if repeat else (16,4)):
            image,doc=inputs(k)
            result["images"][str(k)]=doc
            result["results"][str(k)]={}
            names=NAMES
            if repeat:
                old=json.loads((REPORTS/"gki-combined.json").read_text())["results"][str(k)]
                names=[n for n in NAMES if any(old[n]["tests"].values())]
                assert names, "no earlier failure to repeat"
            for n in names:
                files={
                    "threadinfotest":(W/"out/align-host"/n,threads["built"][n+"-fixed"]),
                    "locktest":(W/"out/align-arena"/n,arena["binaries"][n+"-fixed"]),
                }
                patches=[threads["patch"],arena["patch"]]
                if n=="t15":patches.extend(json.loads((REPORTS/"candidate-build.json").read_text())["patches"].values())
                result["patches"][n]=patches
                record=test(n,kernel=(image,doc["sha256"]),filesystem=fs,data_tmp=True,
                            fixtures=files,candidate=candidate_source() if n=="t15" else None,
                            prefix=("retry-" if repeat else "")+f"combined-{k}-")
                assert record["page_kib"]==k
                result["results"][str(k)][n]=record
                save(REPORTS/("gki-repeat.json" if repeat else "gki-combined.json"),result)
if __name__=="__main__":
    assert __debug__
    check("--repeat" in sys.argv)
