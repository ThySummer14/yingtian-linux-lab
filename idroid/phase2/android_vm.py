# SPDX-License-Identifier: GPL-3.0-or-later
"""Disposable AOSP ARM64 AVD with its own home, data path, console and shell.
Dedicated local adb server, device serial allowlist. No phone or user account.
The guide experiment installs the signed app only in its disposable image.
"""
from panel_build import SDK
from lab import *
from contextlib import contextmanager
import socket
import tempfile

EMU=SDK/"emulator/emulator"
SYS=SDK/"system-images/android-37.2/default/arm64-v8a"
RUNS=WORK/"e"
RUNS.mkdir(exist_ok=True)

def backend_matches(kind, label):
    # The lab host was an M6. Keep the renderer check on other Apple Silicon hosts.
    if kind == "host":
        return re.fullmatch(r"Goldfish GFXStream \(Apple M[1-9]\d*(?: Pro| Max| Ultra)?\)", label) is not None
    return label.startswith({"lavapipe": "Goldfish GFXStream (llvmpipe",
                             "swiftshader": "Goldfish GFXStream (SwiftShader"}[kind])


def ports():
    with socket.socket() as con, socket.socket() as bridge, socket.socket() as server:
        numbers=[]
        for f in [con,bridge,server]:
            f.bind(("127.0.0.1",0))
            numbers.append(f.getsockname()[1])
        assert len(set(numbers))==3 and min(numbers)>6000
        return numbers

@contextmanager
def session(driver="swiftshader",timeout=110,ram_mib=3072):
    assert ram_mib in (3072,8192)
    assert driver in {"swiftshader","lavapipe","host"}
    assert SYS.is_dir() and EMU.exists()
    # No user AVDs and no reserved developer ports. Use a unique AVD directory for each run.
    with tempfile.TemporaryDirectory(dir=RUNS) as home:
        h=Path(home)
        av=h/"a"
        disk=av/"ylab.avd"
        for d in [disk,h/"t",h/"u"]:d.mkdir(parents=True)
        (av/"ylab.ini").write_text("avd.ini.encoding=UTF-8\npath="+str(disk)+"\ntarget=android-37.2\n")
        (disk/"config.ini").write_text(f"""AvdId=ylab
avd.ini.displayname=ylab
abi.type=arm64-v8a
tag.id=default
tag.display=Default
hw.cpu.arch=arm64
hw.cpu.ncore=3
hw.ramSize={ram_mib}
hw.gpu.enabled=yes
hw.lcd.width=900
hw.lcd.height=1440
hw.lcd.density=200
hw.keyboard=yes
hw.audioInput=no
hw.camera.front=none
hw.camera.back=none
hw.mainKeys=no
hw.gps=no
disk.dataPartition.size=4G
image.sysdir.1=system-images/android-37.2/default/arm64-v8a/
"""+"hw.sdCard=no\n")
        con,bridge,server=ports()
        adb=SDK/"platform-tools/adb"
        e=env(HOME=h,TMPDIR=h/"t",ANDROID_HOME=SDK,ANDROID_SDK_ROOT=SDK,ANDROID_USER_HOME=h/"u",
              ANDROID_AVD_HOME=av,ANDROID_EMULATOR_HOME=h/"u",ANDROID_ADB_SERVER_PORT=server,
              ADB_SERVER_SOCKET="tcp:127.0.0.1:"+str(server),ANDROID_SDK_HOME=h,
              ADB_MDNS="0",ADB_MDNS_AUTO_CONNECT="0",ADB_LOCAL_TRANSPORT_MAX_PORT="5553")
        cmd=[EMU,"-avd","ylab","-no-snapshot","-no-window","-no-audio","-no-boot-anim","-no-metrics",
             "-no-sim","-camera-front","none","-camera-back","none","-gpu",driver,"-memory",str(ram_mib),
             "-ports",str(con)+","+str(bridge),"-network-user-mode-options","restrict=on",
             "-wifi-user-mode-options","restrict=on"]
        def spawn(args):
            return subprocess.Popen(list(map(str,args)),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,env=e,cwd=h,start_new_session=True)
        # This server never uses 5037. No USB device can match the synthetic serial below.
        daemon=spawn([adb,"-L","tcp:"+str(server),"--one-device","ylab-emulator-only","server","nodaemon"])
        emulator=None
        try:
            time.sleep(1.2)
            def a(args,limit=15,must=True):
                assert daemon.poll() is None
                return run([adb,"-H","127.0.0.1","-P",server,*args],h,timeout=limit,extra=e,must=must)
            assert a(["devices"])[1].strip()=="List of devices attached"
            emulator=spawn(cmd)
            endpoint="127.0.0.1:"+str(bridge)
            serial="emulator-"+str(con)
            start=time.monotonic()
            direct=False
            status=""
            while time.monotonic()-start<timeout:
                assert emulator.poll() is None, "AOSP emulator stopped"
                listing=[l.split()[:2] for l in a(["devices"])[1].splitlines()[1:] if l.strip()]
                assert all(x[0] in {serial,endpoint} for x in listing), "device outside isolated lab"
                up=[x[0] for x in listing if x[1]=="device"]
                if up:
                    device=up[0]
                    status="starting"
                    if a(["-s",device,"shell","getprop","sys.boot_completed"],10,False)[1].strip()=="1":
                        break
                elif not listing and time.monotonic()-start>12 and not direct:
                    a(["connect",endpoint],10,False)
                    direct=True
                elif listing:
                    status=listing[0][1]
                time.sleep(1.2)
            else:
                raise RuntimeError("AOSP device did not start, adb state "+status)
            def call(args,limit=60,must=True):
                assert emulator.poll() is None and device in {serial,endpoint}
                return a(["-s",device,*args],limit,must)
            _,txt=call(["shell","getprop ro.product.cpu.abi; getprop ro.build.version.sdk_full; getconf PAGE_SIZE; getprop ro.build.type"])
            fields=txt.strip().splitlines()
            assert fields[0]=="arm64-v8a" and fields[3]=="userdebug",fields[:4]
            print("isolated ARM64 AOSP",fields,driver,flush=True)
            mem=int(call(["shell","grep ^MemTotal: /proc/meminfo"])[1].split()[1])
            yield call,dict(abi=fields[0],api=fields[1],page_bytes=int(fields[2]),variant=fields[3],renderer=driver,ram_mib=ram_mib,memtotal_kib=mem)
        finally:
            for proc in (emulator,daemon):
                if proc is None or proc.poll() is not None:continue
                os.killpg(proc.pid,signal.SIGTERM)
                try:proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL)
                    proc.wait(timeout=10)
if __name__=="__main__":
    with session(timeout=55) as (call,info):
        print(call(["shell","command -v app_process; command -v dalvikvm; command -v cmd; command -v timeout; getprop ro.hardware.vulkan; getprop ro.product.device"])[1][:118])
