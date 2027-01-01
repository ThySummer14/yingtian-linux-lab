# SPDX-License-Identifier: GPL-3.0-or-later
"""Run project test ELFs in a fresh, diskless, offline ARM64 Linux guest."""
import gzip
import shlex
import stat
import struct
from lab import *

LAB_ROOT = ROOT.parent if (ROOT.parent/"vm").is_dir() else ROOT.parent/"yingtian-linux-lab"
VM = Path(os.environ.get("LAB_VM", LAB_ROOT/".work"))
INITRD = VM/"vm/initramfs.gz"
IMAGE = VM/"vm/Image"
Q = VM/"tools/runtime"
OUT = W/"vm"
OUT.mkdir(exist_ok=True)

class Newc:
    def __init__(self, name):
        self.fp = gzip.GzipFile(str(name), "wb", compresslevel=1, mtime=0)
        self.n=0
    def add(self,name,data=b"",mode=stat.S_IFREG | 0o755,rdev=(0,0)):
        self.n+=1
        assert ".." not in Path(name).parts and not name.startswith("/")
        filename=name.encode()+b"\x00"
        header=[self.n,mode,0,0,1,0,len(data),0,0,*rdev,len(filename),0]
        prefix=b"070701"+b"".join(b"%08x"%n for n in header)+filename
        self.fp.write(prefix+b"\0"*(-len(prefix)%4))
        self.fp.write(data)
        self.fp.write(b"\0"*(-len(data)%4))
    def finish(self):
        self.add("TRAILER!!!",mode=0)
        self.fp.close()

START = r"""#!/busybox sh
export PATH=/bin:/usr/bin
/busybox --install -s /bin
mount -t devtmpfs none /dev
mount -t proc none /proc
mount -t sysfs none /sys
mkdir -p /data/local/tmp/idroid /var/tmp /dev/shm /dev/pts /usr/bin /root
mount -t devpts none /dev/pts
mount -t tmpfs none /dev/shm
mount -t tmpfs none /tmp
ln -s /proc/self/fd /dev/fd
ln -s /bin/env /usr/bin/env
ip link set lo up
ip -4 addr show lo
export TMPDIR=/tmp HOME=/root
ulimit -c 0
echo LABVM_BEGIN
uname -srmo
head -1 /proc/self/smaps | cut -d' ' -f2
grep -m1 KernelPageSize /proc/self/smaps
cd /
"""
END = r"""
echo LABVM_END
sync
poweroff -f
"""
def launch(tag,script,files,timeout=980,memory=2560,kernel=None,filesystem=None):
    boot_image,pin=kernel or (IMAGE,"0c57da85c644612106cba32d3528151c73b752ad72eb0f20b898f677406e5e65")
    assert digest(boot_image)==pin
    assert digest(INITRD)=="620488c22bb4ee41c8fa1931bb9f141b20cbe82ed2e2baab56af854d93d7caf8"
    busy=subprocess.check_output(["/usr/bin/tar","-xOf",INITRD,"busybox"])
    image=OUT/(tag+".gz")
    arc=Newc(image)
    dirs={"bin","dev","proc","sys","tmp","build","build/host","data","data/local","data/local/tmp","data/local/tmp/idroid"}
    for dest in files:
        dirs.update(x.as_posix() for x in Path(dest).parents if x.as_posix()!=".")
    for d in sorted(dirs,key=lambda s:(s.count("/"),s)):arc.add(d,mode=stat.S_IFDIR|0o755)
    arc.add("busybox",busy)
    start=START
    if kernel is not None:
        # Android GKI has no devtmpfs. These entries are data in this diskless
        # initramfs, never created on the host. No physical device is passed through.
        start=START.replace("mount -t devtmpfs none /dev","")
        for name,major,minor in (("null",1,3),("zero",1,5),("full",1,7),("random",1,8),
                                 ("urandom",1,9),("tty",5,0),("console",5,1),("ptmx",5,2)):
            arc.add("dev/"+name,mode=stat.S_IFCHR|0o600,rdev=(major,minor))
    if filesystem is not None:
        # Only a newly created, empty ext4 image carried inside this private ramdisk.
        assert kernel and filesystem.is_file() and filesystem.resolve().is_relative_to(W/"tmp")
        assert filesystem.stat().st_size==64*1024**2
        arc.add("scratch.ext4",filesystem.read_bytes(),stat.S_IFREG|0o600)
        arc.add("dev/loop0",mode=stat.S_IFBLK|0o600,rdev=(7,0))
        arc.add("dev/loop-control",mode=stat.S_IFCHR|0o600,rdev=(10,237))
        start=start.replace("mount -t tmpfs none /tmp", """
mount -t ext4 -o loop /scratch.ext4 /tmp || { echo LAB_EXT4_FAILED; poweroff -f; }
mount | grep ' on /tmp '
echo LAB_EXT4_OK
""")
    arc.add("init",(start+"\n"+script+"\n"+END).encode())
    for dest,src in files.items():
        arc.add(dest,src if isinstance(src,bytes) else src.read_bytes())
    arc.finish()
    cmd=[Q/"bin/qemu-system-aarch64","-L",Q/"share/qemu","-no-user-config","-nodefaults","-no-reboot",
        "-display","none","-monitor","none","-serial","file:"+str(W/"log"/(tag+".serial")),"-nic","none",
        "-machine","virt,gic-version=3","-accel","hvf","-cpu","host","-smp","4","-m",f"{memory}M",
        "-kernel",boot_image,"-initrd",image,"-append","console=ttyAMA0 rdinit=/init panic=3 loglevel=4"]
    print("boot",tag, image.stat().st_size,flush=True)
    code,text=run(cmd,timeout=timeout,extra={"DYLD_LIBRARY_PATH":Q/"lib"},log=tag,must=False)
    text+= (W/"log"/(tag+".serial")).read_text(errors="replace")
    text=text.replace("\r","")
    if code!=0 or "LABVM_END" not in text:
        print(code, text[:450], text[-820:],flush=True)
        raise RuntimeError(tag)
    return text

DATA_TMP="""
mkdir -p /tmp/test-data
mount -o bind /tmp/test-data /data/local/tmp || { echo LABDATA_FAILED; poweroff -f; }
mount | grep ' on /data/local/tmp type ext4 ' && echo LABDATA_EXT4_OK
"""
def test(n,previous=False,candidate=None,kernel=None,prefix="",filesystem=None,data_tmp=False,fixtures=None):
    manifest="native-ndk29.json" if previous else "native.json"
    b=json.loads((REPORTS/manifest).read_text())["builds"][n]
    build=W/"out"/n/"ndk29" if previous else W/n/"build"
    if candidate is not None:
        build,b=candidate
    tests=b["tests"]
    # Linux CI has booted long before this test runs. A brand-new QEMU
    # instance has not. Run other tests before the location fixture.
    order=[k for k in tests if k not in ("sensorstest","locktest")]+["sensorstest","locktest"]
    files={"build/host/"+t:build/"host"/t for t in order}
    if fixtures:
        assert set(fixtures)=={"threadinfotest","locktest"}
        tests=tests.copy()
        for name,(replacement,sha) in fixtures.items():
            assert name in tests and digest(replacement)==sha
            files["build/host/"+name]=replacement
            tests[name]=sha
    for name,path in files.items():
        assert digest(path)==tests[Path(name).name]
    binary=build/"android/ikernel"
    assert digest(binary)==b["kernel"]["sha256"]
    files["ikernel"]=binary
    assert all(re.fullmatch("[a-z0-9_]+",t) for t in tests)
    script="""
    # ikernel raises its own soft limit. Standalone fixtures need it too.
    ulimit -Sn 4096 || exit 2
    echo LABNOFILE "$(ulimit -Sn)"
    /ikernel > /tmp/usage 2>&1
    echo APP_CLI $?; head -1 /tmp/usage
    for t in """+" ".join(order)+""";do
        if [ "$t" = sensorstest ]; then
           while [ "$(cut -d. -f1 /proc/uptime)" -lt 36 ]; do /busybox sleep 1; done
        fi
        echo LABCASE_START "$t" "$(cut -d. -f1 /proc/uptime)"
        timeout -s KILL 40 /build/host/$t >/tmp/test.log 2>&1
        rc=$?
        echo LABCASE_DONE "$t" "$rc"
        if [ "$rc" != 0 ]; then grep -aiE "FAIL|not ok|unexpected|error:" /tmp/test.log |head -24; tail -8 /tmp/test.log; echo; fi
    done
    """
    if data_tmp:
        assert filesystem is not None
        script=DATA_TMP+script
    raw=launch(prefix+("candidate-" if candidate else "r29-" if previous else "r30-")+n,
               script,files,memory=4096,kernel=kernel,filesystem=filesystem)
    if filesystem is not None:assert "LAB_EXT4_OK" in raw and " on /tmp type ext4 " in raw
    if data_tmp:assert "LABDATA_EXT4_OK" in raw
    assert "LABNOFILE 4096" in raw
    assert "Initramfs unpacking failed" not in raw
    assert "usage: ikernel --root" in raw and "127.0.0.1" in raw
    cases=re.findall(r"^LABCASE_DONE (\w+) (\d+)$",raw,re.M)
    assert [c for c,_ in cases]==order,len(cases)
    result={c:int(rc) for c,rc in cases}
    print(n, len(cases),{k:v for k,v in result.items() if v},flush=True)
    return dict(linux=re.search(r"^Linux [^\n]+",raw,re.M)[0],page_kib=int(re.search(r"KernelPageSize:\s+(\d+)",raw)[1]),
                cli_usage=True,soft_nofile=4096,sensor_uptime=int(re.search(r"LABCASE_START sensorstest (\d+)",raw)[1]),tests=result,passed=sum(not x for x in result.values()))
if __name__=="__main__":
    assert __debug__
    previous="--ndk29" in sys.argv
    results={n:test(n,previous) for n in NAMES}
    save(REPORTS/("vm-fixed-ndk29.json" if previous else "vm-fixed.json"),{"results":results,"network":False,"disks":0,"linux_sha256":digest(IMAGE),
                          "tools_initramfs_sha256":digest(INITRD),"qemu":digest(Q/"bin/qemu-system-aarch64")})
