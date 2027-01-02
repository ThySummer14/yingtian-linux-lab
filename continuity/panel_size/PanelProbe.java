package dev.idroid.panel;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

// The replay inserts the pinned source fragments at the markers below.
final class PanelProbe {
    record Context(int cap, boolean portrait, List<String> extra) {}

    static final class Device {
        static int[] macPanelGeometry(Context c) {
            return MacDesktop.resolvePanelGeometry(null, false, c.cap(), 3408, 2272, 320, c.portrait());
        }
    }

    static final class Kernel {
        static String cached;
        static String cachedMacPanelSpec() { return cached; }
        static String effectiveMacPanelSpec(Context c) {
            return effectiveMacPanelSpec(c, BootStats.withoutPhonePackageFlags(c.extra()));
        }
        // RESOLVER
    }

    static final class Gpu {
        // HOST_METHOD
        static String mode(Context c, String macPanelSpec) {
            List<String> cmd = new ArrayList<>();
            // HOST_ARGS
            if (cmd.size() != 2 || !cmd.get(0).equals("--mode")) throw new AssertionError(cmd);
            return cmd.get(1);
        }
    }

    static int aspectMillionths(Context context) {
        float defaultAspect;
        // VIEW
        return Math.round(defaultAspect * 1_000_000);
    }

    public static void main(String[] cases) {
        // GPU_CHECKS
        for (String row : cases) {
            String[] columns = row.split(":", -1);
            List<String> extra = columns[4].isEmpty() ? List.of() : List.of(columns[4].split(" "));
            Context c = new Context(Integer.parseInt(columns[1]), columns[2].equals("1"), extra);
            String panel = Kernel.effectiveMacPanelSpec(c);
            String mode = Gpu.mode(c, panel);
            // When attached, a new settings value only applies on the next boot.
            boolean attached = columns[3].equals("1");
            Kernel.cached = attached ? panel : null;
            Context view = attached ? new Context(c.cap(), c.portrait(), List.of()) : c;
            System.out.println(columns[0] + " " + panel + " " + mode + " " + aspectMillionths(view));
        }
    }
}
