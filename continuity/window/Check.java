package lab.yingtian.window;

import static lab.yingtian.window.Panel.*;

import android.app.Activity;
import android.app.Instrumentation;
import android.app.UiAutomation;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.hardware.DataSpace;
import android.hardware.HardwareBuffer;
import android.hardware.SyncFence;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.SurfaceControl;
import java.time.Duration;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

/** Compare six states in this test app's own window. No whole-display capture. */
public final class Check extends Instrumentation {
    private static native boolean begin(boolean direct, boolean copy, int w, int h);
    private static native HardwareBuffer take(int step);
    private static native boolean retired(int step);
    private static native boolean done();
    private static native int bridge();
    private static native void enqueue(SurfaceControl.Transaction tx, SurfaceControl layer,
                                       HardwareBuffer buffer, int index);
    private static native boolean outstanding(int index);
    private static native int awaitRelease(int index);
    private static native HardwareBuffer controlFrame();

    private static final long USAGE = HardwareBuffer.USAGE_GPU_SAMPLED_IMAGE
            | HardwareBuffer.USAGE_COMPOSER_OVERLAY;
    private final AtomicBoolean duplicate = new AtomicBoolean();
    private final StringBuilder report = new StringBuilder();
    private final int[] offset = new int[2];
    private int[] previous;
    private CompletableFuture<SyncFence> pending;
    private UiAutomation ui;
    private Panel app;
    private SurfaceControl layer;
    private String route, mode, api, size;
    private boolean ndk, control;
    private int step, reason, released, validFences;

    @Override public void onCreate(Bundle params) {
        super.onCreate(params);
        route = params == null ? null : params.getString("route");
        mode = params == null ? null : params.getString("mode");
        api = params == null ? null : params.getString("api");
        size = params == null ? null : params.getString("size");
        start();
    }

    private static void require(boolean ok) {
        if (!ok) throw new IllegalStateException();
    }

    private void prepare() {
        reason = 2;
        ui = getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES |
                UiAutomation.FLAG_DONT_USE_ACCESSIBILITY);
        Intent intent = new Intent(getTargetContext(), Panel.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        app = (Panel) startActivitySync(intent);
        waitForIdleSync();
        long end = SystemClock.elapsedRealtime() + 6000;
        do {
            runOnMainSync(() -> {
                if (!app.hasWindowFocus() || !app.ready || !app.view.getHolder().getSurface().isValid()) return;
                app.view.getLocationInWindow(offset);
                layer = new SurfaceControl.Builder().setParent(app.view.getSurfaceControl())
                        .setName("window-test").setOpaque(true).setFormat(PixelFormat.RGBA_8888)
                        .setBufferSize(W, H).build();
            });
            if (layer != null) return;
            SystemClock.sleep(40);
        } while (SystemClock.elapsedRealtime() < end);
        require(false);
    }

    private void commit(SurfaceControl.Transaction tx) throws InterruptedException {
        reason = 6;
        CountDownLatch committed = new CountDownLatch(1);
        tx.addTransactionCommittedListener(Runnable::run, committed::countDown);
        tx.apply();
        require(committed.await(4, TimeUnit.SECONDS));
    }

    private CompletableFuture<SyncFence> send() throws Exception {
        reason = 4;
        CompletableFuture<SyncFence> fence = new CompletableFuture<>();
        // The producer has already waited for the acquire fence.
        try (HardwareBuffer buffer = control ? controlFrame() : take(step);
             SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
            require(buffer != null);
            reason = 5;
            require(buffer.getWidth() == W && buffer.getHeight() == H && buffer.getLayers() == 1 &&
                    buffer.getFormat() == HardwareBuffer.RGBA_8888 && (buffer.getUsage() & USAGE) == USAGE);
            tx.setLayer(layer, 2).setPosition(layer, B, B).setDataSpace(layer, DataSpace.DATASPACE_SRGB);
            if (ndk) {
                enqueue(tx, layer, buffer, step);
            } else {
                tx.setBuffer(layer, buffer, null, f -> {
                    if (!fence.complete(f)) {
                        duplicate.set(true);
                        if (f != null) f.close();
                    }
                });
            }
            commit(tx.setVisibility(layer, true));
        }
        return ndk ? null : fence;
    }

    // A transaction commit alone cannot establish that the old buffer is idle.
    // Wait on the instrumentation thread, never on the callback thread.
    private void retire(int index) throws Exception {
        reason = 7;
        if (ndk) {
            int state = awaitRelease(index);
            if (state == 0 && control) return;
            require(state == 1 || state == 2);
            if (state == 1) ++validFences;
        } else {
            try (SyncFence old = pending.get(5, TimeUnit.SECONDS)) {
                reason = 18;
                require(old != null);
                reason = 8;
                if (old.isValid()) ++validFences;
                require(old.await(Duration.ofSeconds(4)));
            } catch (java.util.concurrent.TimeoutException e) {
                pending.thenAccept(f -> { if (f != null) f.close(); });
                if (!control) throw e;
                return;
            }
        }
        reason = 9;
        require(!duplicate.get() && released == index - 1 && (control || retired(index)));
        ++released;
    }

    private void detach(String test) throws Exception {
        reason = 6;
        CountDownLatch notification = new CountDownLatch("plain".equals(test) ? 0 : 1);
        try (SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
            if (ndk) enqueue(tx, layer, null, 0);
            else tx.setBuffer(layer, null);
            tx.reparent(layer, null);
            switch (test) {
                case "commit":
                    tx.addTransactionCommittedListener(Runnable::run, notification::countDown);
                    break;
                case "complete":
                    tx.addTransactionCompletedListener(Runnable::run, stats -> notification.countDown());
                    break;
                case "plain": break;
                default: throw new IllegalStateException();
            }
            tx.apply();
        }
        layer.release();
        require(!layer.isValid());
        layer = null;
        require(notification.await(4, TimeUnit.SECONDS));
    }

    private void finishFrames() throws Exception {
        step = 5;
        if (control && "swap".equals(mode)) {
            // Replace the final producer frame before detaching. This disposable
            // framework allocation is outside the parent bounds and is never reused.
            try (HardwareBuffer blank = HardwareBuffer.create(1, 1, HardwareBuffer.RGBA_8888, 1,
                         USAGE | HardwareBuffer.USAGE_GPU_COLOR_OUTPUT);
                 SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
                commit(tx.setPosition(layer, -2, -2).setBuffer(layer, blank));
            }
            retire(1);
            detach("plain");
        } else {
            // No additional listener on a real producer's empty transaction.
            detach(control ? mode : "plain");
            retire(control ? 1 : 4);
        }
        pending = null;
        check();
    }

    private static int expected(int n, int x, int y) {
        if (n == 0 || n == 5 || x < 0 || y < 0 || x >= W || y >= H) return Color.MAGENTA;
        int dx = Math.max(0, Math.abs(2 * (x % 167) - 161) - 90);
        int dy = Math.max(0, Math.abs(2 * (y % 103) - 97) - 42);
        boolean card = dx * dx + dy * dy <= 400;
        if (n == 2 && x >= 12 && x < 111 && y >= 16 && y < 83)
            return card ? 0xff40803f : 0xff00807f;
        if (n == 3) return card ? 0xff807f00 : Color.GREEN;
        return card ? 0xff80007f : Color.BLUE;
    }

    private int[] sample() {
        reason = 10;
        require(app.ready && app.generation == 1);
        Bitmap own = ui.takeScreenshot(app.getWindow());
        if (own == null) return null;
        Bitmap readable = null;
        try {
            readable = own.getConfig() == Bitmap.Config.HARDWARE ?
                    own.copy(Bitmap.Config.ARGB_8888, false) : own;
            int[] pixels = new int[WIDTH * HEIGHT];
            readable.getPixels(pixels, 0, WIDTH, offset[0], offset[1], WIDTH, HEIGHT);
            return pixels;
        } finally {
            if (readable != null && readable != own) readable.recycle();
            own.recycle();
        }
    }

    private void rotateWithFrame() throws InterruptedException {
        // Only a throwaway test Activity. The producer is blocked on frame two.
        reason = 19;
        int[] angles = {UiAutomation.ROTATION_FREEZE_90, UiAutomation.ROTATION_FREEZE_180,
                       UiAutomation.ROTATION_FREEZE_270, UiAutomation.ROTATION_FREEZE_0};
        int[] transforms = {SurfaceControl.BUFFER_TRANSFORM_ROTATE_90,
                            SurfaceControl.BUFFER_TRANSFORM_ROTATE_180,
                            SurfaceControl.BUFFER_TRANSFORM_ROTATE_270,
                            SurfaceControl.BUFFER_TRANSFORM_IDENTITY};
        require(app.getDisplay().getRotation() == 0 && step == 2);
        try {
            for (int i = 0; i < angles.length; ++i) {
                reason = 19;
                int target = angles[i];
                require(ui.setRotation(target));
                if (W == 3408) {
                    runOnMainSync(() -> app.fitRotatedLayer(target));
                    try (SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
                        commit(tx.setBufferTransform(layer, transforms[i]));
                    }
                    reason = 19;
                }
                long end = SystemClock.elapsedRealtime() + 3500;
                AtomicBoolean ready = new AtomicBoolean();
                do {
                    SystemClock.sleep(60);
                    runOnMainSync(() -> {
                        if (!app.ready || !app.hasWindowFocus() || app.getDisplay().getRotation() != target)
                            return;
                        android.view.View decor = app.getWindow().getDecorView();
                        boolean landscape = W == 3408 ? target % 2 == 0 : target % 2 == 1;
                        if ((decor.getWidth() > decor.getHeight()) != landscape ||
                                app.view.getWidth() != WIDTH || app.view.getHeight() != HEIGHT) return;
                        app.view.getLocationInWindow(offset);
                        ready.set(true);
                    });
                } while (!ready.get() && SystemClock.elapsedRealtime() < end);
                require(ready.get() && app.generation == 1);
                check(6 + i);
                reason = 19;
                require((ndk ? outstanding(2) : !pending.isDone()) && app.getDisplay().getRotation() == target);
            }
        } finally {
            require(ui.setRotation(UiAutomation.ROTATION_UNFREEZE));
        }
    }

    private void check() { check(step); }

    private void check(int event) {
        int unavailable = 0, transientMismatch = 0, matches = 0;
        long end = SystemClock.elapsedRealtime() + (W == 320 ? 4500 : 12000);
        do {
            SystemClock.sleep(50);
            int[] pixels = sample();
            if (pixels == null) {
                ++unavailable;
                matches = 0;
                continue;
            }
            int changed = 0, content = 0, unexpected = 0, border = 0;
            for (int i = 0; i < pixels.length; ++i) {
                int x = i % WIDTH - B, y = i / WIDTH - B;
                // Invert the requested clockwise transform before comparing a held landscape frame.
                if (event >= 6 && W == 3408) {
                    int u = x, v = y;
                    switch (event) {
                        case 6: x = v; y = H - 1 - u; break;
                        case 7: x = W - 1 - u; y = H - 1 - v; break;
                        case 8: x = W - 1 - v; y = u; break;
                        default: break;
                    }
                }
                if (pixels[i] != expected(step, x, y)) {
                    ++unexpected;
                    if (x < 0 || y < 0 || x >= W || y >= H) ++border;
                }
                if (pixels[i] != Color.MAGENTA) ++content;
                if (previous != null && pixels[i] != previous[(y + B) * (W + 2 * B) + x + B]) ++changed;
            }
            if (unexpected > 0) {
                reason = border > 0 ? 11 : content == 0 ? 12 : changed == 0 ? 13 : 14;
                ++transientMismatch;
                matches = 0;
            } else if (++matches == 2) {
                reason = 15;
                int changeCount = event >= 6 || step == 0 ? 0 : step == 2 ? 99 * 67 : W * H;
                require(changed == changeCount && content == (step == 0 || step == 5 ? 0 : W * H));
                require(!duplicate.get());
                if (control) require(released <= (step == 5 ? 1 : 0));
                else require(released == Math.max(0, step - 1));
                if (event < 6) previous = pixels;
                report.append(';').append(event).append(',').append(matches).append(',').append(changed)
                        .append(',').append(content).append(',').append(unexpected).append(',').append(border)
                        .append(',').append(unavailable).append(',').append(transientMismatch)
                        .append(',').append(released).append(',').append(validFences);
                return;
            }
        } while (SystemClock.elapsedRealtime() < end);
        require(false);
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        boolean ok = false;
        reason = 1;
        try {
            control = "control".equals(route);
            require(control || "reader".equals(route) || "ahb".equals(route));
            require("java".equals(api) || "ndk".equals(api));
            ndk = "ndk".equals(api);
            if (control)
                require("plain".equals(mode) || "commit".equals(mode) || "complete".equals(mode) || "swap".equals(mode));
            else
                require("original".equals(mode) || "copy".equals(mode) ||
                        ("turn".equals(mode) && ("small".equals(size) || "wide".equals(size))));
            require(!control || "small".equals(size));
            useSize(size);
            boolean copy = "copy".equals(mode);
            System.loadLibrary("flow");
            prepare();
            check();
            reason = 3;
            if (!control) require(begin("ahb".equals(route), copy, W, H));
            for (step = 1; step <= (control ? 1 : 4); ++step) {
                CompletableFuture<SyncFence> next = send();
                if (step > 1) retire(step - 1);
                pending = next;
                check();
                if (step == 2 && "turn".equals(mode)) rotateWithFrame();
            }
            finishFrames();
            reason = 16;
            require(control || (pending == null && released == 4 && done()));
            reason = 17;
            int path = control ? 2 : bridge();
            require(path == (control ? 2 : copy ? 1 : 0) && !duplicate.get());
            result.putString("window", "ok;" + size + ";" + api + ";" + route + ";" + mode + ";" + path + report);
            ok = true;
        } catch (Exception | LinkageError error) {
            result.putString("window", "stop;" + step + ";" + reason);
        } finally {
            previous = null;
            if (layer != null) layer.release();
            if (app != null) runOnMainSync(() -> app.finish());
        }
        finish(ok ? Activity.RESULT_OK : Activity.RESULT_CANCELED, result);
    }
}
