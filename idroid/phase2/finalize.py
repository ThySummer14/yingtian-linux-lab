# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the original nextest transcripts and keep one authoritative summary per source pin."""
from shader_candidate import evidence,report,REPORTS,NAMES,W,json,save

def merge():
    full=json.loads((REPORTS/"nextest.json").read_text())
    final=json.loads((REPORTS/"translation.json").read_text())
    assert set(final)==set(NAMES)
    details={}
    for n in NAMES:
        item=final[n]
        txt=(W/"log"/("group-"+n+"-translation.txt")).read_text()
        parsed=report(txt,item["exit"])
        assert parsed["complete"] and {k:item[k] for k in parsed}==parsed
        details[n]=evidence(txt)
        full[n]["translation"]=item
    save(REPORTS/"nextest.json",full)
    save(REPORTS/"translation-delta.json",details)

if __name__=="__main__":
    assert __debug__
    merge()
