# SPDX-License-Identifier: GPL-3.0-or-later
"""Run CI host tests against the full, original Android Java/Kotlin class trees."""
from panel_build import *

HID="GamepadAudio GamepadInput GamepadPairing GamepadRumble GamepadTouch KeyboardUsage MouseState".split()
PANEL="GpuDriver ExitArchive Locales SendActivity SendActivityStream TvRemote".split()
ANDROID_ONLY=set("""AmbientLight AudioEof AudioFocusGain AudioVolumeReconnect CameraProfile
GamepadExtras HapticTiming InstallHistory InstallShare LogTail MacMenuBar""".split())
EXTRA="""AlarmPair AndroidFolderStream AppCrashes AudioIdlePolicy CountdownPair StopwatchPair AmbientLight AudioCatchUp AudioEof AudioFocusGain AudioReconnectPolicy AudioVolumeReconnect
AvcProtocol BatteryPrompt BluetoothAttributes BluetoothDiscovery BluetoothHandoff BluetoothRfcomm
BluetoothSbc BluetoothSink BootStats BootWait ByteSize CameraFlash CameraLensGeometry CameraMetering
CameraProfile CameraSelection CameraYuv CellularMapping ColorTransformState DesktopShape DeviceTier ExitSummary
ExternalTouch ExternalTrackpad GamepadExtras GamepadLifecycle GpuCacheKey HapticDetector HapticTiming
IconCache InstallHistory InstallShare KeyboardLease LocalSocketInput LocationProviders LockScreen LogTail
LogcatCoverage MacDesktop MacKeyMap MacMenuBar MotionSensorsCompassReset NetworkReport PadFocus PadMotion
PenState PhantomGuide PhoneDisplay PosterCache RichTapWorker RimTouch ScrollPacing ThermalSnapshot
TouchSlots TouchpadScroll VisionPointer VolumeKeys VolumeSync WifiScanGate""".split()
HOST="FileWrites GamepadAudio MacKeyMapChar LogTail MotionAxes NetworkSummary OrientationLockSync PanelOutbox PanelOutput SendToAndroidState TorchLink UpdateVersion".split()
PKG="dev.idroid.panel."
def javaargs():
    return [FULL_JDK/"bin/java","-Djava.io.tmpdir="+str(W/"tmp"),"-Duser.home="+str(W/"home"),"-Xmx512m"]
def javac(srcs,output,cp,cwd,log):
    return run([FULL_JDK/"bin/javac","--release","8","-encoding","UTF-8","-Xlint:-options","-cp",cp,
        "-d",output,*srcs],cwd,log=log,must=False)

def clock(n):
    # The upstream clock test needs a scripted peer, not the production HostSocket.
    r=W/n
    d=W/"out"/n/"clock"
    d.mkdir(exist_ok=True)
    sources=sorted((r/"tests/host/clock-stubs").rglob("*.java"))
    types="ClockLink NativeCountdown NativeStopwatch NativeAlarms CountdownPair StopwatchPair AlarmPair"
    sources.extend(r/"app/src/dev/idroid/panel"/(t+".java") for t in types.split())
    sources.append(r/"tests/host/NativeClockProtocolTest.java")
    rc,_=javac(sources,d,str(d),r,"javac-clock-"+n)
    if rc:return "compile"
    return run(javaargs()+["-cp",d,PKG+"NativeClockProtocolTest"],r,log="clock-"+n,must=False)[0]

def checks(n):
    r=W/n
    classes=r/"build/apk/classes"
    assert (classes/"dev/idroid/panel/Gpu.class").exists()
    out={}
    for group,names,where,jar in [("hid",HID,"host",JAR),("panel",PANEL,"android",SDK/"platforms/android-37.0/android.jar"),
          ("extra",EXTRA,"android",SDK/"platforms/android-37.2/android.jar"),
          ("other",[k for k in HOST if k not in HID],"host",JAR)]:
        f=W/"out"/n/group
        f.mkdir(parents=True,exist_ok=True)
        cp=str(classes)+":"+str(jar)
        sources={t:r/"tests"/where/(t+"Test.java") for t in names}
        present={t:path for t,path in sources.items() if path.exists()}
        if group in ("hid","panel"): assert len(present)==len(sources)
        rc,txt=javac(present.values(),f,cp,r,"javac-"+group+"-"+n)
        results={}
        for t,path in present.items():
            if rc:
                e,msg=javac([path],f,cp,r,"javac-"+t+"-"+n)
                if e:
                    results[t]="compile"
                    continue
            if group=="extra" and t in ANDROID_ONLY: continue
            e,msg=run(javaargs()+["-cp",str(f)+":"+cp,PKG+t+"Test"],r,log="java-"+t+"-"+n,must=False,timeout=70)
            results[t]=e
        print(n,group,len(results),{t:v for t,v in results.items() if v},flush=True)
        out[group]=results
    out["clock"]={"NativeClockProtocol":clock(n)}
    print(n,"clock",out["clock"],flush=True)
    return dict(tests=out,android_runtime_only=sorted(t for t in ANDROID_ONLY if
                (r/"tests/android"/(t+"Test.java")).is_file()),gradle_classes=len(list(classes.rglob("*.class"))),
                gpu_class=digest(classes/"dev/idroid/panel/Gpu.class"),
                gpu_source=digest(r/"app/src/dev/idroid/panel/Gpu.java"))
if __name__=="__main__":
    assert __debug__
    out={}
    for n in NAMES:
        out[n]=checks(n)
        save(REPORTS/"panel.json",out)
