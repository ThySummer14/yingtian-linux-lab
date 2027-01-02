package lab.yingtian.panel;

import static lab.yingtian.panel.Panel.*;

import android.app.Activity;
import android.app.Instrumentation;
import android.app.UiAutomation;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.hardware.HardwareBuffer;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.SurfaceControl;
import android.view.View;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

public final class Check extends Instrumentation {
    private static native HardwareBuffer card(int fault);
    private final int[] offset = new int[2];
    private final StringBuilder report = new StringBuilder();
    private UiAutomation ui;
    private Panel app;
    private SurfaceControl layer;
    private int stage, reason, uploads, commits, released, missing, transientMismatch;
    private boolean state;

    @Override public void onCreate(Bundle params) {
        super.onCreate(params);
        start();
    }

    private void require(boolean ok) {
        if (!ok) throw new IllegalStateException();
    }

    private void ready(boolean visible) {
        reason = 2;
        long end = SystemClock.elapsedRealtime() + 6000;
        do {
            runOnMainSync(() -> {
                state = app.hasWindowFocus() && app.ready == visible &&
                        (visible ? app.view.getHolder().getSurface().isValid() : app.destroyed == 1);
                if (visible && state) app.view.getLocationInWindow(offset);
            });
            if (state) return;
            SystemClock.sleep(40);
        } while (SystemClock.elapsedRealtime() < end);
        require(false);
    }

    private void commit(SurfaceControl.Transaction tx) throws InterruptedException {
        reason = 3;
        CountDownLatch done = new CountDownLatch(1);
        tx.addTransactionCommittedListener(Runnable::run, done::countDown);
        tx.apply();
        require(done.await(4, TimeUnit.SECONDS));
        ++commits;
    }

    private void upload(int fault) throws InterruptedException {
        reason = 4;
        if (layer == null) runOnMainSync(() -> {
            layer = new SurfaceControl.Builder().setParent(app.view.getSurfaceControl())
                    .setName("panel-card").setOpaque(false).setFormat(PixelFormat.RGBA_8888)
                    .setBufferSize(W, H).build();
        });
        reason = 5;
        try (HardwareBuffer buffer = card(fault);
             SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
            require(buffer != null && buffer.getWidth() == W && buffer.getHeight() == H &&
                    buffer.getFormat() == HardwareBuffer.RGBA_8888);
            tx.setLayer(layer, 2).setPosition(layer, B, B).setBuffer(layer, buffer)
                    .setVisibility(layer, true);
            commit(tx);
            ++uploads;
        }
    }

    private void toggle(boolean visible) throws InterruptedException {
        try (SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
            commit(tx.setVisibility(layer, visible));
        }
    }

    private void detach() throws InterruptedException {
        try (SurfaceControl.Transaction tx = new SurfaceControl.Transaction()) {
            commit(tx.setVisibility(layer, false).setBuffer(layer, null).reparent(layer, null));
        }
        layer.release();
        require(!layer.isValid());
        ++released;
        layer = null;
    }

    private static int background(int step) {
        return step == 10 ? Color.MAGENTA : step >= 3 && step <= 9 ? Color.GREEN : Color.BLUE;
    }

    private static int expected(int step, int x, int y, boolean injected) {
        int bg = background(step);
        if (step <= 0 || step == 4 || step == 9 || step == 10 || step == 12) return bg;
        int dx = x < 36 ? 2 * x + 1 - 72 : x >= 126 ? 2 * x + 1 - 252 : 0;
        int dy = y < 28 ? 2 * y + 1 - 56 : y >= 70 ? 2 * y + 1 - 140 : 0;
        if (dx * dx + dy * dy > 400) return bg;
        if (injected && step == 6 && x == 54 && y == 36) return 0xff800000;
        if (injected && step == 7 && x == 52 && y == 37) return 0xff207f00;
        return bg == Color.BLUE ? 0xff80007f : 0xff807f00;
    }

    // Never request a display capture. Inspect this app's small rectangle and discard it in place.
    private int[] observe() {
        reason = 6;
        Bitmap own = ui.takeScreenshot(app.getWindow());
        if (own == null) {
            ++missing;
            return null;
        }
        Bitmap roi = null;
        Bitmap readable = null;
        int[] data = new int[WIDTH * HEIGHT];
        try {
            roi = Bitmap.createBitmap(own, offset[0], offset[1], WIDTH, HEIGHT);
            readable = roi.getConfig() == Bitmap.Config.HARDWARE ? roi.copy(Bitmap.Config.ARGB_8888, false) : roi;
            readable.getPixels(data, 0, WIDTH, 0, 0, WIDTH, HEIGHT);
        } finally {
            if (readable != null && readable != roi) readable.recycle();
            if (roi != null && roi != own) roi.recycle();
            own.recycle();
        }
        int red = 0, green = 0, blue = 0, covered = 0, changed = 0;
        int unexpected = 0, border = 0;
        for (int i = 0; i < data.length; ++i) {
            int x = i % WIDTH - B, y = i / WIDTH - B;
            int got = data[i];
            if (got != expected(stage, x, y, true)) {
                ++unexpected;
                if (x < 0 || x >= W || y < 0 || y >= H) ++border;
            }
            if (got != background(stage)) ++covered;
            if (stage > 0 && got != expected(stage - 1, x, y, true)) ++changed;
            int diff = got ^ expected(stage, x, y, false);
            if ((diff & 0xff0000) != 0) ++red;
            if ((diff & 0xff00) != 0) ++green;
            if ((diff & 0xff) != 0) ++blue;
        }
        if (unexpected != 0) {
            ++transientMismatch;
            reason = border != 0 ? 7 : unexpected == 1 ? 8 : covered == 0 ? 9 : 10;
            return null;
        }
        return new int[]{covered, changed, red, green, blue, unexpected, border};
    }

    private void check() {
        long end = SystemClock.elapsedRealtime() + 4500;
        int matches = 0;
        missing = 0;
        transientMismatch = 0;
        do {
            SystemClock.sleep(50);
            int[] row = observe();
            if (row == null) matches = 0;
            else if (++matches == 2) {
                report.append(';').append(stage).append(',').append(app.created).append(',')
                        .append(app.destroyed).append(',').append(app.posts).append(',').append(uploads)
                        .append(',').append(commits).append(',').append(released).append(',').append(matches);
                for (int value : row) report.append(',').append(value);
                report.append(',').append(missing).append(',').append(transientMismatch);
                return;
            }
        } while (SystemClock.elapsedRealtime() < end);
        require(false);
    }

    private void exercise() throws InterruptedException {
        for (stage = 0; stage < 13; ++stage) {
            reason = 11;
            switch (stage) {
                case 0: ready(true); runOnMainSync(() -> app.background(Color.BLUE)); break;
                case 1: upload(0); break;
                case 2: SystemClock.sleep(180); break;
                case 3: runOnMainSync(() -> app.background(Color.GREEN)); break;
                case 4: toggle(false); break;
                case 5: toggle(true); break;
                case 6: upload(1); break;
                case 7: upload(2); break;
                case 8: upload(0); break;
                case 9: case 12: detach(); break;
                case 10: runOnMainSync(() -> app.view.setVisibility(View.INVISIBLE)); ready(false); break;
                case 11:
                    runOnMainSync(() -> app.view.setVisibility(View.VISIBLE));
                    ready(true);
                    runOnMainSync(() -> app.background(Color.BLUE));
                    upload(0);
                    break;
                default: throw new IllegalStateException();
            }
            check();
        }
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        boolean ok = false;
        reason = 1;
        try {
            System.loadLibrary("card");
            ui = getUiAutomation(UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES |
                    UiAutomation.FLAG_DONT_USE_ACCESSIBILITY);
            Intent intent = new Intent(getTargetContext(), Panel.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            app = (Panel) startActivitySync(intent);
            waitForIdleSync();
            exercise();
            ok = true;
        } catch (Exception | LinkageError error) {
            result.putString("panel", "stop;" + stage + ";" + reason);
        } finally {
            if (layer != null) layer.release();
            if (app != null) runOnMainSync(() -> app.finish());
        }
        if (ok) result.putString("panel", "ok" + report);
        finish(ok ? Activity.RESULT_OK : Activity.RESULT_CANCELED, result);
    }
}
