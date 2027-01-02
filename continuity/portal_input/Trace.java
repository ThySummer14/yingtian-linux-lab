package com.anland.consumer;

// No Android classes, files, or live input. The runner inserts one pinned geometry method.
public final class Trace {
    int customScreenWidth, customScreenHeight, viewWidth, viewHeight;
    boolean autoStretch;
    float surfaceScale = 1.25f, surfaceOffsetX = 16, surfaceOffsetY = 8;
    // COORDINATES

    static void emit(TabletInput.Frame f) {
        System.out.println(f.toolId + " " + f.toolType + " " + f.capabilities + " " +
            f.deviceId + " " + f.x + " " + f.y + " " + f.pressure + " " +
            f.tiltX + " " + f.tiltY + " " + f.distance + " " + f.flags + " " +
            f.buttons + " " + f.timeMsec);
    }

    void draw(int turn) {
        boolean portrait = turn % 2 == 1;
        customScreenWidth = portrait ? 512 : 768;
        customScreenHeight = portrait ? 768 : 512;
        autoStretch = turn >= 2;
        viewWidth = customScreenWidth * 3 / 2;
        viewHeight = customScreenHeight * 5 / 4;
        TabletInput input = new TabletInput(Trace::emit);
        float[] tilt = TabletInput.projectTilt(0.4f, 1.2f);
        int[][] path = {{3,13}, {3,3}, {10,3}, {12,5}, {12,7}, {10,9}, {3,9}};
        int[] buttons = {0,1,3,2,0,0,0};
        for (int i = 0; i < 10; i++) {
            int k = Math.max(0, Math.min(path.length - 1, i - 1));
            float x = path[k][0] * customScreenWidth / 16f;
            float y = path[k][1] * customScreenHeight / 16f;
            float[] xy = convertToNativeCoords(autoStretch ? x * 1.5f : x * surfaceScale + surfaceOffsetX,
                                             autoStretch ? y * 1.25f : y * surfaceScale + surfaceOffsetY);
            boolean down = i >= 1 && i <= 7;
            input.update(new TabletInput.Sample(17, 9, TabletInput.TOOL_PEN,
                TabletInput.CAP_PRESSURE | TabletInput.CAP_TILT | TabletInput.CAP_DISTANCE,
                xy[0], xy[1], down ? i / 8f : 0, tilt[0], tilt[1], down ? 0 : 0.25f,
                i != 9, down, false, buttons[k], 1000 + i * 10));
        }
        input.update(new TabletInput.Sample(17, 9, TabletInput.TOOL_ERASER, 7,
            50, 40, 0.5f, 10, -15, 0, true, true, false, TabletInput.BUTTON_PRIMARY, 1110));
        input.cancelAll(1120);
    }

    public static void main(String[] args) {
        for (int i = 0; i < 4; i++) new Trace().draw(i);
    }
}
