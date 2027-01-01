// SPDX-License-Identifier: GPL-3.0-or-later
package dev.idroid.panel;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.zip.ZipEntry;

/** Use iDroid's cache summary and archive writers, never the sharing UI.
 * Only the probe in a disposable emulator and our synthetic header go into the archive. */
public final class GpuExportProbe {
    private static void emit(GpuAppProbe c, File home, File dest) throws Exception {
        File dir = new File(dest.getParent(), "tmp-archives");
        File zipped = LogShare.archive(dir, out -> {
            out.putNextEntry(new ZipEntry("device.txt"));
            out.write(("- GPU driver: " + Gpu.driverSummary(c,home) + "\n")
                .getBytes(StandardCharsets.UTF_8));
            out.closeEntry();
            LogShare.tail(out, "gpu-probe.log", new File(home,"gpu-probe.log"), 16L << 20);
        });
        Files.move(zipped.toPath(),dest.toPath());
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 1 || !args[0].matches("/data/local/tmp/ylab-probe/(base|t15)"))
            throw new IllegalArgumentException();
        File root = new File(args[0]);
        GpuAppProbe c = new GpuAppProbe(root,"AUTO");
        for (Device guest : new Device[]{Device.MAC,Device.PAD}) {
            Device.select(c,guest);
            File home=Kernel.home(c);
            if (Device.current(c)!=guest || new File(home,Gpu.DRIVER).exists())
                throw new AssertionError("expected clean guest");
            c.pkg.lastUpdateTime=1;
            Gpu.Probe decision=Gpu.probe(c);
            if (decision!=Gpu.Probe.YES) throw new AssertionError("no system driver");
            emit(c,home,new File(root,guest.name()+"-active.zip"));
            c.pkg.lastUpdateTime=2; // Change only the fixture package timestamp.
            emit(c,home,new File(root,guest.name()+"-updated.zip"));
            System.out.println("LAB_EXPORT "+guest.name());
        }
    }
}
