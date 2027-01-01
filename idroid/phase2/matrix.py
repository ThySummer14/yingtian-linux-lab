# SPDX-License-Identifier: GPL-3.0-or-later
from panel_tests import *
import csv
import io
from collections import Counter

def matrix(n):
    r=W/n
    cp=str(r/"build/apk/classes")+":"+str(SDK/"platforms/android-37.0/android.jar")
    f=W/"out"/n/"matrix"
    f.mkdir(parents=True,exist_ok=True)
    e,t=javac([HERE/"DriverMatrix.java"],f,cp,r,"matrix-build-"+n)
    assert not e,t[-700:]
    _,t=run(javaargs()+["-cp",str(f)+":"+cp,PKG+"DriverMatrix",f,n],r,log="matrix-"+n)
    data=list(csv.DictReader(io.StringIO(t)))
    assert len(data)==2880
    (REPORTS/("matrix-"+n+".csv")).write_text(t)
    return data

def main():
    a,b=map(matrix,NAMES)
    attrs=["guest","shim","turnip","panvk","kbase","preference","history","ram_gib"]
    def key(x):return tuple(x[k] for k in attrs)
    assert len({key(x) for x in a})==len(a)
    diff=Counter()
    for x,y in zip(a,b,strict=True):
        assert key(x)==key(y)
        diff.update(k for k in x if x[k]!=y[k])
    assert list(diff)==["full_reader_override"]
    brief=[row for row in b if row["ram_gib"]=="16" and row["preference"]=="AUTO"
           and row["panvk"]==row["turnip"]=="true" and (row["kbase"]=="true" or row["history"]=="clean")]
    out=dict(cases_per_version=len(a),differences=dict(diff),t15_selected=brief)
    save(REPORTS/"matrix.json",out)
    print(len(a),dict(diff))
if __name__=="__main__":
    assert __debug__
    main()
