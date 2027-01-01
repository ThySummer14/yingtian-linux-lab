# SPDX-License-Identifier: GPL-3.0-or-later
"""Count intermittent outcomes of the unmodified fileport host fixture, in isolation."""
from gki_ext import *

def main():
    assert __debug__
    output={"results":{},"binaries":{}}
    files={}
    for n in NAMES:
        f=W/n/"build/host/fileporttest"
        pin=json.loads((REPORTS/"native.json").read_text())["builds"][n]["tests"]["fileporttest"]
        assert digest(f)==pin
        output["binaries"][n]=pin
        files[n]=f
    with tempfile.TemporaryDirectory(dir=W/"tmp") as scratch:
        fs=blank(Path(scratch))
        for k in BLOBS:
            image,doc=inputs(k)
            raw=launch("repeat-fileport-"+str(k),DATA_TMP+"""
            ulimit -Sn 4096 || exit 2
            i=0
            while [ "$i" -lt 12 ]; do
                for name in base t15; do
                    timeout -s KILL 20 /$name > /tmp/testlog 2>&1
                    echo REPEAT "$name" "$?" "$(grep -c 'writer >= 0' /tmp/testlog)"
                done
                i=$((i+1))
            done
            """,files,memory=1900,kernel=(image,doc["sha256"]),filesystem=fs,timeout=550)
            assert "LABDATA_EXT4_OK" in raw
            results={n:[] for n in NAMES}
            for n,code,where in re.findall(r"REPEAT (\w+) (\d+) (\d+)",raw):
                results[n].append(dict(exit=int(code),writer_assertion=int(where)>0))
            assert all(len(x)==12 for x in results.values())
            output["results"][str(k)]=results
            print(k,{n:sum(x["exit"]==0 for x in rows)for n,rows in results.items()},flush=True)
            save(REPORTS/"fileport-repeat.json",output)

if __name__=="__main__":main()
