# SPDX-License-Identifier: GPL-3.0-or-later
"""Generate a portable result viewer. It never reads input from the user's device."""
import base64
import csv
import hashlib
import json
from pathlib import Path

from diagnose import ADVICE,FEATURES
from driver_profile import INFO,VERSION,EXPLANATIONS

P=Path(__file__).resolve().parent
R=P/"reports"

def payload():
    data={"matrix":{},"guides":{},"advice":ADVICE,"features":FEATURES,
          "known":INFO,"version":VERSION,"explain":EXPLANATIONS}
    for label in ("base","t15"):
        with (R/("matrix-"+label+".csv")).open(encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row["ram_gib"]!="16" or not all(row[k]=="true" for k in ("turnip","panvk","shim")): continue
                key=".".join(row[k] for k in ("guest","preference","history","kbase"))
                if label=="base":
                    assert key not in data["matrix"] and row["full_reader_override"]=="false"
                    data["matrix"][key]={"order":row["order"]}
                else:
                    rec=data["matrix"][key]
                    assert rec["order"]==row["order"]
                    rec.update(reader=row["full_reader_override"]=="true",cap=row["auto_cap60"]=="true")
    assert len(data["matrix"])==144 and all("reader" in x for x in data["matrix"].values())
    for guest in ("mac","pad"):
        for renderer in ("host","lavapipe","swiftshader"):
            tag=guest+"-"+renderer+"-8192"
            result=json.loads((R/("guide-"+tag+".json")).read_text())
            d=dict(chip=result["platform"]["vulkan"][0],system=result["guest"],
                   version=result["version"],ok=result["gpu_ok"],driver=result["driver"],
                   space=result["page_free_required"],download=result["page_download"])
            if d["ok"]:
                b=(P/"screens"/(tag+".png")).read_bytes()
                assert hashlib.sha256(b).hexdigest()==result["image_sha256"]
                d["image"]="data:image/png;base64,"+base64.b64encode(b).decode()
            else:
                assert result["missing_features"] and not d["driver"]
            data["guides"][guest+"-"+renderer]=d
    return data

def render():
    template=(P/"viewer.template.html").read_text()
    assert template.count("<!--DATA-->")==1
    content=json.dumps(payload(),ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c")
    return template.replace("<!--DATA-->",content)

if __name__=="__main__":
    (P/"iDroid-GPU.html").write_text(render())
