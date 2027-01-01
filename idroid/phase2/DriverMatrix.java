// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

import java.io.File;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/** Synthetic environment, real compiled selection methods. No Android device is queried. */
public final class DriverMatrix {
    static void check(boolean ok) { if (!ok) throw new AssertionError(); }

    private static List<String> record(String scenario, String current) {
        switch (scenario) {
            case "clean": return Collections.emptyList();
            case "system":
            case "lost": return Arrays.asList("system",current);
            case "panvk": return Arrays.asList("panvk",current);
            case "panvk-small": return Arrays.asList("panvk",current,"small");
            case "system-adapt": return Arrays.asList("system",current,"adapt");
            case "update": return Arrays.asList("panvk",current.replace("app1","app2"));
            case "ota": return Arrays.asList("panvk",current.replace("os1","os2"));
            case "mode": return Arrays.asList("panvk",Gpu.driverStamp("app1 os1",Gpu.DriverMode.PANVK));
            default: throw new AssertionError(scenario);
        }
    }

    public static void main(String[] args) throws Exception {
        File lostDir=new File(args[0]);
        check(lostDir.isDirectory());
        Files.write(new File(lostDir,"gpu-host.log").toPath(),"(rt-device-lost)\n".getBytes(StandardCharsets.UTF_8));
        Method reader=null;
        try {
            reader=Gpu.class.getDeclaredMethod("preferReader",Device.class,Gpu.Attempt.class,String.class,String.class);
        } catch (NoSuchMethodException absent) {
            check(args[1].equals("base"));
        }
        check((reader!=null)==args[1].equals("t15"));
        System.out.println("guest,shim,turnip,panvk,kbase,preference,history,ram_gib,order,full_reader_override,renderbox,auto_cap60");
        boolean[] bits={false,true};
        for (Device d:new Device[]{Device.MAC,Device.PAD})
        for (int pkg=0;pkg<5;pkg++)
        for (boolean kbase:bits)
        for (Gpu.DriverMode mode:Gpu.DriverMode.values())
        for (String history:new String[]{"clean","system","panvk","panvk-small","system-adapt","lost","update","ota","mode"}) {
            boolean shim=pkg!=0,panvk=pkg==3||pkg==4,turnip=pkg==2||pkg==4;
            String stamp=Gpu.driverStamp("app1 os1",mode);
            List<String> saved=record(history,stamp);
            List<Gpu.Driver> avail=new ArrayList<>();
            avail.add(Gpu.Driver.SYSTEM);
            if (turnip) avail.add(Gpu.Driver.TURNIP);
            if (Gpu.includePanvk(panvk,kbase,mode)) avail.add(Gpu.Driver.PANVK);
            boolean prefer=turnip && Gpu.preferTurnip("lost".equals(history)?lostDir:null,saved,stamp,d,false);
            List<Gpu.Driver> drivers=Gpu.orderDrivers(avail,mode,prefer,saved,stamp);
            List<Gpu.Attempt> attempts=Gpu.attempts(d,drivers,shim,false,false);
            Gpu.promoteRemembered(attempts,saved,stamp);
            Gpu.Attempt first=attempts.get(0);
            if (mode==Gpu.DriverMode.AUTO) {
                if ("clean".equals(history)||"update".equals(history)||"ota".equals(history)||"mode".equals(history))
                    check(first.driver==Gpu.Driver.SYSTEM && !first.small && !first.adapt);
                if ("panvk-small".equals(history)&&panvk&&kbase)
                    check(first.driver==Gpu.Driver.PANVK && first.small);
                if ("lost".equals(history))
                    check(first.driver==(d==Device.MAC&&turnip ? Gpu.Driver.TURNIP : Gpu.Driver.SYSTEM));
            }
            if (mode==Gpu.DriverMode.PANVK && panvk) check(first.driver==Gpu.Driver.PANVK);
            if (mode==Gpu.DriverMode.SYSTEM) check(first.driver==Gpu.Driver.SYSTEM);
            StringBuilder order=new StringBuilder();
            for (Gpu.Attempt a:attempts) {
                if (a.driver==Gpu.Driver.PANVK) check(panvk && (kbase||mode==Gpu.DriverMode.PANVK));
                if (a.driver==Gpu.Driver.TURNIP) check(turnip);
                if (a.adapt) check(shim);
                check(!a.probe.cpuRendering());
                if (order.length()>0)order.append('>');
                order.append(a.driver.id).append('/').append(a.mode().isEmpty()?"full":a.mode()).append('/').append(a.probe);
            }
            boolean force=reader!=null && (Boolean)reader.invoke(null,d,first,"yingtian","M367FC");
            if (reader!=null) {
                check(force==(Boolean)reader.invoke(null,d,first,"YINGTIAN","other"));
                check(force==(Boolean)reader.invoke(null,d,first,"other","m367fc"));
                check(!(Boolean)reader.invoke(null,d,first,"unknown","unknown"));
                check(force==(d==Device.MAC && Gpu.supportsRenderBoxGpu(first)));
            }
            for (int ram:new int[]{6,8,12,16}) {
                boolean cap=Gpu.capsAutoRefreshTo60(d,first,ram*1073741824L,0,false);
                check(cap==(ram==6||first.small));
                System.out.println(d+","+shim+","+turnip+","+panvk+","+kbase+","+mode+","+history+","+ram+","+order+","+force+","+Gpu.supportsRenderBoxGpu(first)+","+cap);
            }
        }
    }
}
