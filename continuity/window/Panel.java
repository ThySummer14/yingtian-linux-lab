package lab.yingtian.window;

import android.app.Activity;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.PorterDuff;
import android.os.Bundle;
import android.view.Gravity;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.widget.FrameLayout;

public final class Panel extends Activity implements SurfaceHolder.Callback {
    static final int B = 6;
    static int W, H, WIDTH, HEIGHT;

    // Each instrumentation invocation gets a fresh process and a fixed panel.
    static void useSize(String size) {
        if (W != 0) throw new IllegalStateException();
        switch (size) {
            case "small": W = 320; H = 192; break;
            case "wide": W = 3408; H = 2272; break;
            case "tall": W = 2272; H = 3408; break;
            default: throw new IllegalArgumentException();
        }
        WIDTH = W + 2 * B;
        HEIGHT = H + 2 * B;
    }
    SurfaceView view;
    volatile boolean ready;
    volatile int generation;

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.BLACK);
        view = new SurfaceView(this);
        view.setZOrderOnTop(true);
        view.getHolder().addCallback(this);
        root.addView(view, new FrameLayout.LayoutParams(WIDTH, HEIGHT, Gravity.CENTER));
        setContentView(root);
    }

    // Keep the same SurfaceView and swap its rectangle around the held buffer.
    void fitRotatedLayer(int turn) {
        ready = false;
        WIDTH = (turn % 2 == 1 ? H : W) + 2 * B;
        HEIGHT = (turn % 2 == 1 ? W : H) + 2 * B;
        view.setLayoutParams(new FrameLayout.LayoutParams(WIDTH, HEIGHT, Gravity.CENTER));
    }

    @Override public void surfaceCreated(SurfaceHolder holder) { ++generation; }
    @Override public void surfaceDestroyed(SurfaceHolder holder) { ready = false; }
    @Override public void surfaceChanged(SurfaceHolder holder, int format, int w, int h) {
        if (w != WIDTH || h != HEIGHT) return;
        Canvas canvas = holder.lockCanvas();
        if (canvas == null) return;
        try {
            canvas.drawColor(Color.MAGENTA, PorterDuff.Mode.SRC);
        } finally {
            holder.unlockCanvasAndPost(canvas);
        }
        ready = true;
    }
}
