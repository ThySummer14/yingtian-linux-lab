# SPDX-License-Identifier: GPL-3.0-or-later
"""Use Google's paired AOSP kernel images as separate diskless, offline test guests."""
import base64
from vm import *

REV="2f9157ee30383c0296faadbc601121d4f8e53222"
BASE="https://android.googlesource.com/kernel/prebuilts/6.12/arm64/+/"+REV+"/"
BLOBS={4:("","1402bdad977d6337e16bcdb2302b16669b82f691","51e719a865d96a29a019e3fc9ab41e5f4404bfd9"),
       16:("16k/","ecdeb89f48f9c6041a260530ffde4b8ed3dc72e8","449364737b32829c85f9b8e2b606bf2db621eeac")}

def inputs(k):
    sub,pin,gz=BLOBS[k]
    dst=W/"deps"/f"Image-6.12-{k}k"
    url=BASE+sub+"kernel-6.12"
    if not dst.exists():
        for suffix in ["-gz",""]:
            rc,txt=run(["curl","--proto","=https","--proto-redir","=https","-sSfL","--max-time","150",
                         "--retry","1","--max-filesize","100000000",url+suffix+"?format=TEXT"],
                         timeout=350,must=False)
            if rc:
                print(k,suffix,rc,txt[-100:],flush=True)
                continue
            b=base64.b64decode(txt.strip(),validate=True)
            if suffix:
                assert blob_id(b)==gz
                b=gzip.decompress(b)
            if blob_id(b)!=pin:continue
            assert b[56:60]==b"ARM\x64"
            dst.write_bytes(b)
            break
    assert blob_id(dst.read_bytes())==pin
    return dst,dict(url=url,blob=pin,sha256=digest(dst),bytes=dst.stat().st_size)

def main():
    assert __debug__
    path=REPORTS/"gki-inputs.json"
    images={}
    for k in BLOBS:
        _,entry=inputs(k)
        print(k,entry["bytes"],entry["sha256"],flush=True)
        images[str(k)]=entry
        save(path,images)
    if "--fetch" in sys.argv:return
    target=REPORTS/"gki.json"
    results={}
    for k in BLOBS:
        image,doc=inputs(k)
        if "--smoke" in sys.argv:
            raw=launch(f"gki-smoke-{k}","echo 'GKI_DONE'",{},timeout=45,memory=1536,kernel=(image,doc["sha256"]))
            print([ln for ln in raw.splitlines() if ln.startswith(("Linux ","KernelPageSize","GKI_DONE"))],flush=True)
            continue
        results[str(k)]={}
        for n in NAMES:
            record=test(n,kernel=(image,doc["sha256"]),prefix=f"gki-{k}-")
            assert record["page_kib"]==k
            results[str(k)][n]=record
            save(target,dict(images=images,results=results,qemu=digest(Q/"bin/qemu-system-aarch64"),
                             tools_initramfs_sha256=digest(INITRD),network=False,disks=0))
if __name__=="__main__":main()
