// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 the iDroid authors. See vendor/README.md and phase2/LICENSE.
// Derived from TeslaZY/iDroid at 31e3dabffc3c66d01e780ddb2f755d787cf554b0 by replay_matrix.py on 2027-01-01.
// Extracted method bodies, reduced declarations, no Android resources or host launch.
package dev.idroid.panel;
import java.io.*;
import java.util.*;
enum Device {PHONE, PAD, MAC, WATCH, TV, HOMEVIEW, VISION;
    static Device[] listed() {
        return new Device[] {PHONE, PAD, MAC, WATCH, TV, HOMEVIEW, VISION};
    }
}
final class Gpu {
    enum DriverMode {AUTO,TURNIP,PANVK,SYSTEM}
    enum Driver {
        SYSTEM("system", "the device's driver"),
        TURNIP("turnip", "Turnip"),
        PANVK("panvk", "PanVK");
        final String id, label;
        Driver(String id, String label) { this.id = id; this.label = label; }
    }
    enum Probe {
        YES, EXPERIMENTAL, APPS, SERVICES, NO_HOST, REFUSED, FAILED;
        boolean cpuRendering() {
            return this == SERVICES || this == NO_HOST || this == REFUSED || this == FAILED;
        }
    }
    static final class Attempt {
        final Driver driver;
        final boolean small, adapt;
        final Probe probe;

        Attempt(Driver driver, boolean small, boolean adapt, Probe probe) {
            this.driver = driver;
            this.small = small;
            this.adapt = adapt;
            this.probe = probe;
        }
        String name() {
            return driver.label + (adapt ? " through the 1.3 adapter" : "");
        }
        String mode() {
            return adapt ? "adapt" : small ? "small" : "";
        }
    }
    static List<Attempt> attempts(Device device, List<Driver> drivers, boolean shim, boolean appsOnly, boolean cpu) {
        List<Attempt> order = attempts(device, drivers, shim, appsOnly && device != Device.VISION);
        // APPS still disables Metal for backboardd. Both backboardd and
        // wakeboardd need it for the simulated headset's display.
        if (device == Device.VISION)
            order.removeIf(a -> a.probe != Probe.YES && a.probe != Probe.EXPERIMENTAL);
        else if (!cpu) order.removeIf(a -> a.probe.cpuRendering());
        return order;
    }
    static List<Attempt> attempts(Device device, List<Driver> drivers, boolean shim, boolean appsOnly) {
        List<Attempt> order = new ArrayList<>();
        for (Driver driver : drivers) {
            Probe mode = driver == Driver.PANVK ? Probe.EXPERIMENTAL : Probe.YES;
            order.add(new Attempt(driver, false, false, appsOnly ? Probe.APPS : mode));
        }
        // A native Vulkan 1.3+ driver passes the unadapted small floor without the adapter
        // (BGR10_XR blends without dualSrcBlend fall back to shader blends, and options() caps
        // its refresh rate at 60 Hz). PanVK's small floor is the full-GPU attempt for a driver
        // that only lacks shaderOutputLayer or 1024-thread compute workgroups (e.g. Mali-G78).
        // Promote it ahead of the system small floor and adapter fallback only when PanVK
        // precedes System (explicit or remembered PanVK); explicit System and fresh Auto keep
        // the system adapter first.
        boolean panvkBeforeSystem = drivers.indexOf(Driver.PANVK) >= 0
                && drivers.indexOf(Driver.PANVK) < drivers.indexOf(Driver.SYSTEM);
        if (device != Device.WATCH) {
            for (Driver driver : drivers) {
                if (driver == Driver.SYSTEM && (device == Device.PHONE || device == Device.PAD || device == Device.VISION))
                    order.add(new Attempt(Driver.SYSTEM, true, false, appsOnly ? Probe.APPS : Probe.YES));
                else if (driver == Driver.PANVK && panvkBeforeSystem)
                    order.add(new Attempt(driver, true, false, appsOnly ? Probe.APPS : Probe.EXPERIMENTAL));
            }
        }
        // Try the system driver with the 1.3 adapter for Vulkan 1.1/1.2 devices before
        // settling for lower-tier fallbacks. Start with apps only; the probe log says
        // whether the adapter can bridge ordered attachment access for the compositor.
        if (shim && device == Device.PHONE)
            order.add(new Attempt(Driver.SYSTEM, true, true, Probe.APPS));
        for (Driver driver : drivers) {
            if (device == Device.WATCH)
                order.add(new Attempt(driver, true, false, Probe.APPS));
            else if (driver == Driver.PANVK) {
                if (!panvkBeforeSystem)
                    order.add(new Attempt(driver, true, false, appsOnly ? Probe.APPS : Probe.EXPERIMENTAL));
            } else if (device == Device.PHONE && driver != Driver.SYSTEM)
                order.add(new Attempt(driver, true, false, Probe.SERVICES));
        }
        if (shim && device != Device.PHONE)
            order.add(new Attempt(Driver.SYSTEM, true, true, device == Device.MAC ? Probe.YES : Probe.APPS));
        return order;
    }
    static void promoteRemembered(List<Attempt> order, List<String> record, String currentStamp) {
        if (order.isEmpty() || record.size() < 3 || !currentStamp.equals(record.get(1))) return;
        String savedDriver = record.get(0), savedMode = record.get(2);
        if (savedMode.isEmpty() || !order.get(0).driver.id.equals(savedDriver)) return;
        for (int i = 1; i < order.size(); i++) {
            Attempt a = order.get(i);
            if (a.driver.id.equals(savedDriver) && a.mode().equals(savedMode)) {
                order.remove(i);
                order.add(0, a);
                return;
            }
        }
    }
    static List<Driver> orderDrivers(List<Driver> available, DriverMode pref, boolean preferTurnip,
                                     List<String> saved, String currentStamp) {
        List<Driver> order = new ArrayList<>(available);
        if (pref == DriverMode.SYSTEM) return order;
        Driver chosen = pref == DriverMode.TURNIP ? Driver.TURNIP
                : pref == DriverMode.PANVK ? Driver.PANVK : null;
        if (chosen != null && order.remove(chosen)) {
            order.add(0, chosen);
            return order;
        }
        if (preferTurnip && order.remove(Driver.TURNIP)) {
            order.add(0, Driver.TURNIP);
        } else if (saved.size() >= 2 && currentStamp.equals(saved.get(1))) {
            for (Driver d : order) {
                if (d.id.equals(saved.get(0))) {
                    order.remove(d);
                    order.add(0, d);
                    break;
                }
            }
        }
        return order;
    }
    static boolean includePanvk(boolean packaged, boolean maliKbase, DriverMode mode) {
        return packaged && (maliKbase || mode == DriverMode.PANVK);
    }
    static String formatRecord(Attempt a, String stamp, boolean persistMode) {
        String mode = persistMode ? a.mode() : "";
        return a.driver.id + "\n" + stamp + "\n" + (mode.isEmpty() ? "" : mode + "\n");
    }
    static boolean preferReader(Device guest, Attempt attempt, String device, String model) {
        return guest == Device.MAC && attempt.driver == Driver.SYSTEM
                && attempt.probe == Probe.YES && !attempt.adapt && !attempt.small
                && ("yingtian".equalsIgnoreCase(device) || "M367FC".equalsIgnoreCase(model));
    }
    static boolean supportsRenderBoxGpu(Attempt a) {
        return a != null && !a.small && !a.adapt
                && a.driver == Driver.SYSTEM
                && a.probe == Probe.YES;
    }
    static boolean preferTurnip(File home, List<String> record, String stamp, Device device, boolean preferSoc) {
        boolean stamped = record.size() >= 2 && stamp.equals(record.get(1));
        if (preferSoc && !stamped) return true;
        if (stamped && "turnip".equals(record.get(0))) return true;
        // The probe only creates a device. It can still be lost drawing the first
        // login frame. Check the previous boot's first 64 KiB before clearing it.
        return home != null && device == Device.MAC
                && stamped && "system".equals(record.get(0))
                && says(new File(home, "gpu-host.log"), 0, "(rt-device-lost)");
    }
    static String driverStamp(String baseStamp, DriverMode mode) {
        return baseStamp + " " + mode.name();
    }
    private static boolean says(File log, long from, String what) {
        try (RandomAccessFile r = new RandomAccessFile(log, "r")) {
            r.seek(Math.min(from, r.length()));
            byte[] b = new byte[(int) Math.min(r.length() - r.getFilePointer(), 65536)];
            r.readFully(b);
            return new String(b, java.nio.charset.StandardCharsets.ISO_8859_1).contains(what);
        } catch (IOException e) {
            return false;
        }
    }
    static boolean capsAutoRefreshTo60(Device device, Attempt a, long totalMemoryBytes,
                                       int shortSidePx, boolean midLowCpu) {
        if (device != Device.PHONE) {
            return DeviceTier.preferLightDisplay(totalMemoryBytes, 0, a != null && a.small, false);
        }
        return DeviceTier.preferLightDisplay(totalMemoryBytes, shortSidePx,
                a != null && a.small, midLowCpu);
    }
}
final class DeviceTier {
    static final long LOW_RAM_BYTES = 13L << 29;
    static final int LOW_SHORT_SIDE_PX = 720;
    static boolean preferLightDisplay(long totalMemoryBytes, int shortSidePx,
                                      boolean smallGpu, boolean midLowCpu) {
        if (smallGpu) return true;
        if (totalMemoryBytes > 0 && totalMemoryBytes <= LOW_RAM_BYTES) return true;
        if (shortSidePx > 0 && shortSidePx <= LOW_SHORT_SIDE_PX) return true;
        return midLowCpu;
    }
}
