// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

import android.content.ContextWrapper;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.test.mock.MockPackageManager;
import java.io.File;
import java.lang.reflect.Proxy;
import java.nio.file.Files;
import java.util.List;

/** Fixtures only for Android package metadata, preferences and disposable file paths.
 * Gpu.probe, its child process, driver, log parsing and saved record are all production code. */
@SuppressWarnings("deprecation")
public final class GpuAppProbe extends ContextWrapper {
    final File files;
    final ApplicationInfo info = new ApplicationInfo();
    final String selection;
    final PackageInfo pkg = new PackageInfo();
    final PackageManager packages = new MockPackageManager() {
        @Override public PackageInfo getPackageInfo(String name, int flags) { return pkg; }
    };

    GpuAppProbe(File root, String choice) {
        super(null);
        files = new File(root,"files-"+choice);
        files.mkdirs();
        selection=choice;
        info.nativeLibraryDir=new File(root,"lib").getPath();
        pkg.lastUpdateTime=1;
    }

    @Override public ApplicationInfo getApplicationInfo() { return info; }
    @Override public String getPackageName() { return "dev.idroid.panel"; }
    @Override public PackageManager getPackageManager() { return packages; }
    @Override public File getFilesDir() { return files; }
    @Override public SharedPreferences getSharedPreferences(String name,int mode) {
        return (SharedPreferences)Proxy.newProxyInstance(SharedPreferences.class.getClassLoader(),
            new Class<?>[]{SharedPreferences.class},(obj,method,args)->{
                if (method.getName().equals("getString") || method.getName().equals("getBoolean")) {
                    if (args[0].equals("gpu_driver_mode")) return selection;
                    return args[1];
                }
                throw new AssertionError("unexpected preference method "+method.getName());
            });
    }
    public static void main(String[] args) throws Exception {
        if (args.length != 3 || !args[0].startsWith("/data/local/tmp/ylab-probe/"))
            throw new IllegalArgumentException();
        Device guest=Device.valueOf(args[1]);
        Gpu.DriverMode choice=Gpu.DriverMode.valueOf(args[2]);
        GpuAppProbe c=new GpuAppProbe(new File(args[0]), choice.name());
        Device.select(c,guest);
        File home=Kernel.home(c);
        if (Device.current(c)!=guest || Gpu.DriverMode.current(c)!=choice || Gpu.cpuAllowed(c,home))
            throw new AssertionError("fixture mismatch");
        if (!Gpu.driverModes(c).contains(choice)) throw new AssertionError("missing test choice");
        File record=new File(home,Gpu.DRIVER);
        if (record.exists()) throw new AssertionError("expected a clean case");
        // A second probe exercises the package, preference and system stamp on a warm start.
        for (int cycle=0;cycle<2;++cycle) {
            Gpu.Probe result=Gpu.probe(c);
            List<String> saved=Kernel.lines(record);
            String driver=saved.isEmpty()?"none":saved.get(0);
            if (!driver.matches("system|panvk|turnip|none")) throw new AssertionError();
            boolean valid=saved.size()>1 && saved.get(1).equals(
                Gpu.driverStamp("1 "+android.os.Build.FINGERPRINT,choice));
            String style=saved.size()==3?saved.get(2):saved.isEmpty()?"none":"full";
            if (!style.matches("small|adapt|none|full")) throw new AssertionError();
            File f=new File(home,"gpu-probe.log");
            String log=f.isFile()?new String(Files.readAllBytes(f.toPath()),java.nio.charset.StandardCharsets.UTF_8):"";
            System.out.println("LAB_POLICY "+cycle+" "+result+" "+driver+" "+style
                +" "+valid+" "+Gpu.hasMaliKbase()+" "+Gpu.driverModes(c).size()
                +" "+log.contains("gpu-host: listening on ")+" "+Gpu.missingCapabilities(f,0));
        }
    }
}
