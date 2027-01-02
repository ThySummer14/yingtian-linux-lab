package lab.yingtian.panel;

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
    static final int W = 163, H = 99, B = 6, WIDTH = W + 2 * B, HEIGHT = H + 2 * B;
    SurfaceView view;
    int created, destroyed, posts;
    boolean ready;

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.MAGENTA);
        view = new SurfaceView(this);
        view.setSurfaceLifecycle(SurfaceView.SURFACE_LIFECYCLE_FOLLOWS_VISIBILITY);
        view.setZOrderOnTop(true);
        view.getHolder().addCallback(this);
        root.addView(view, new FrameLayout.LayoutParams(WIDTH, HEIGHT, Gravity.CENTER));
        setContentView(root);
    }

    @Override public void surfaceCreated(SurfaceHolder holder) { ++created; }
    @Override public void surfaceChanged(SurfaceHolder holder, int format, int w, int h) {
        ready = w == WIDTH && h == HEIGHT;
    }
    @Override public void surfaceDestroyed(SurfaceHolder holder) {
        ready = false;
        ++destroyed;
    }

    void background(int color) {
        SurfaceHolder holder = view.getHolder();
        Canvas canvas = holder.lockCanvas();
        if (canvas == null) throw new IllegalStateException();
        try {
            canvas.drawColor(color, PorterDuff.Mode.SRC);
        } finally {
            holder.unlockCanvasAndPost(canvas);
        }
        ++posts;
    }
}
