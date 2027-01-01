# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise the SF parser with a real Android welcome-screen layer. No guest boot or download."""
from guide import *
from frame_check import summarize
import shlex

def main():
    assert __debug__
    assert digest(APK)==SHA
    with session("host",timeout=150,ram_mib=3072) as (call,info):
        assert PACKAGE not in call(["shell","pm list packages "+PACKAGE])[1]
        assert "Success" in call(["install","--no-streaming",APK],limit=115)[1]
        call(["shell","am start -W -n "+PACKAGE+"/.MainActivity"],limit=65)
        time.sleep(2)
        nodes,lines=dump(call,"switch-start")
        assert "Welcome to iDroid" in lines
        def layers():
            _,text=call(["shell","dumpsys SurfaceFlinger --list"])
            # API 37.2 wraps the layer name in RequestedLayerState{... parentId=...}.
            names=[]
            for line in text.splitlines():
                if PACKAGE not in line or len(line)>=260:continue
                part=line.strip().removeprefix("RequestedLayerState{").split(" parentId=",1)[0]
                if "SetupActivity#" in part:names.append(part)
            return names
        def capture(layer):
            assert PACKAGE in layer and "\n" not in layer and len(layer)<260
            rc,t=call(["shell","dumpsys SurfaceFlinger --latency "+shlex.quote(layer)],must=False)
            if rc:return []
            return [s.strip() for s in t.splitlines() if s.strip()]
        # Trigger actual animation before sampling; a static welcome can have
        # only the display period, without any presentation history yet.
        tap_welcome(call,nodes,"iPadOS")
        time.sleep(0.7)
        call(["shell","dumpsys SurfaceFlinger"])
        eligible=layers()
        options=[]
        for layer in eligible:
            data=capture(layer)
            try:r=summarize(data)
            except (ValueError,IndexError):continue
            options.append((r["frames"],layer,data))
        print("application layers",len(eligible),"with timings",len(options),flush=True)
        if not options:
            print([(l[:100],len(capture(l)))for l in eligible][:6],flush=True)
            raise RuntimeError("no welcome layer timestamps")
        _,layer,first=max(options)
        combined=list(first)
        nodes,lines=dump(call,"switch-warm")
        states=[]
        for idx,guest in enumerate(("mac","pad","mac")):
            name,device=GUEST[guest]
            tap_welcome(call,nodes,name)
            time.sleep(0.68)
            assert layer in layers()
            call(["shell","dumpsys SurfaceFlinger"])
            snap=capture(layer)
            combined.extend(snap)
            nodes,lines=dump(call,"switch-"+str(idx))
            assert "Welcome to iDroid" in lines and "Start" in lines
            got=call(["shell","run-as "+PACKAGE+" cat files/device"])[1].strip()
            assert got==device
            states.append(name)
        assert all(len(l.split()) in (1,3) for l in combined)
        # Local timing input stays in private scratch. The three pauses between
        # selections are not meaningful measures of rendering performance.
        (W/"log/welcome.sf").write_text("\n".join(combined)+"\n")
        result=summarize(combined)
        assert result["frames"]>=2
        from vendor.present import frames
        _,times=frames(combined,allow_period_changes=True)
        assert result["frames"]==len(times)
        save(REPORTS/"welcome-trace.json",dict(platform=info,system_selections=states,
             layer="Android iDroid welcome",source_sha256=SHA,windows=1+len(states),
             total_presentations=len(times),start_tapped=False,firmware_download=False))
        print("windows",1+len(states),"presentations",len(times),"selection checks",states,flush=True)

if __name__=="__main__":main()
