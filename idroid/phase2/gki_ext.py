# SPDX-License-Identifier: GPL-3.0-or-later
"""GKI omits CONFIG_TMPFS_XATTR. Use an empty throwaway ext4 file for the guest's /tmp."""
import tempfile
from gki import *

MKE=TOOLS/"android/platform-tools/mke2fs"

def blank(parent,inode=256):
    assert inode in (128,256)
    image=parent/"scratch.ext4"
    with image.open("xb") as f:f.truncate(64*1024**2)
    run([MKE,"-q","-t","ext4","-b","4096","-I",str(inode),"-O","ext_attr,^has_journal",image],
        parent,extra={"MKE2FS_CONFIG":MKE.with_suffix(".conf")},log="lab-mkext4")
    with image.open("rb") as header:
        header.seek(1024+88)
        assert int.from_bytes(header.read(2),"little")==inode
    return image

def main():
    assert __debug__
    with tempfile.TemporaryDirectory(dir=W/"tmp") as temp:
        inode=128 if "--small-inodes" in sys.argv else 256
        data_tmp=inode==256 and "--tmp-only" not in sys.argv
        fs=blank(Path(temp),inode)
        original=digest(fs)
        results={}
        output=dict(mke2fs=digest(MKE),fixture_mib=64,inode_bytes=inode,filesystem="ext4",results=results,
                    disks=0,network=False,images={},candidates="--candidate" in sys.argv)
        if data_tmp:output["data_local_tmp"]="ext4"
        if output["candidates"]:
            assert data_tmp
            from compat import candidate_source
        for k in BLOBS:
            image,doc=inputs(k)
            output["images"][str(k)]=doc
            kernel=(image,doc["sha256"])
            label="gki-final" if data_tmp else "gki-ext" if inode==128 else "gki-ext256"
            raw=launch(f"{label}-smoke-{k}","zcat /proc/config.gz | grep TMPFS_XATTR",
                       {},timeout=35,memory=1280,kernel=kernel,filesystem=fs)
            assert "LAB_EXT4_OK" in raw and " on /tmp type ext4 " in raw
            assert "# CONFIG_TMPFS_XATTR is not set" in raw
            print(k,"GKI /tmp=ext4, tmpfs_xattr off",flush=True)
            if "--smoke" in sys.argv:continue
            results[str(k)]={}
            for n in (["t15"] if output["candidates"] else NAMES):
                candidate=candidate_source() if output["candidates"] else None
                record=test(n,kernel=kernel,prefix=f"{label}-{k}-",filesystem=fs,candidate=candidate,data_tmp=data_tmp)
                assert record["page_kib"]==k and digest(fs)==original
                results[str(k)][n]=record
                save(REPORTS/("gki-ext-candidate.json" if output["candidates"] else label+".json"),output)
if __name__=="__main__":main()
