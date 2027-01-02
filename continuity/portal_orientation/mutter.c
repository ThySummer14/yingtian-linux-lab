// Host stand-ins for the primary monitor and the signal sink. No libinput or Clutter.
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef int gboolean;
typedef int MetaMonitorManager, MetaLogicalMonitor, ClutterSeat;
typedef struct { int x, y, width, height; } MtkRectangle;
#include "events.inc"
_Static_assert(sizeof(struct InputEvent) == 20, "Unexpected event layout");
typedef struct {
    int *backend, *tablet;
    MetaVirtualTabletToolState tablet_tool;
    int64_t event_time_us;
} MetaAnlandInput;
static MtkRectangle layout;
static unsigned warned, samples;
#define FALSE 0
#define CLAMP(a,b,c) fminf(fmaxf(a,b),c)
#define meta_backend_get_monitor_manager(b) (b)
#define meta_monitor_manager_get_primary_logical_monitor(m) (m)
static MtkRectangle meta_logical_monitor_get_layout(int *monitor) {
    assert(monitor);
    return layout;
}
#define meta_backend_get_default_seat(b) (b)
#define clutter_seat_create_virtual_device(s,t) (s)
#define META_VIRTUAL_INPUT_DEVICE_NATIVE(t) (t)
#define META_ANLAND_INPUT_EVENT_HANDLED 1
#define g_get_monotonic_time() 1000000
#define g_warning_once(...) (warned = 1)
static void meta_virtual_input_device_native_notify_tablet_tool(
    int *tablet, int64_t time, const MetaVirtualTabletToolState *tool) {
    assert(tablet && tool->tip_down && tool->in_proximity && !tool->eraser);
    assert(tool->tilt_x == -20 && tool->tilt_y == 30 && tool->distance == 0);
    assert(time == 1000 * (samples + 1));
    ++samples;
}
#include "handlers.inc"

static int dispatch(MetaAnlandInput *input, const struct InputEvent *event,
                    uint32_t input_width, uint32_t input_height) {
    #include "dispatch.inc"
    default: abort();
    }
    return META_ANLAND_INPUT_EVENT_HANDLED;
}

static struct InputEvent read_event(int type) {
    uint32_t header[2];
    struct InputEvent event;
    assert(fread(header, sizeof header, 1, stdin) == 1);
    assert(header[0] == 102 && header[1] == sizeof event);
    assert(fread(&event, sizeof event, 1, stdin) == 1 && event.type == (uint32_t)type);
    return event;
}

int main(int argc, char **argv) {
    assert(argc == 3);
    int backend = 1;
    MetaAnlandInput state = {.backend = &backend}, *input = &state;
    uint32_t input_width = atoi(argv[1]), input_height = atoi(argv[2]);
    layout = (MtkRectangle){13, 29, input_width / 2, input_height / 2};
    struct InputEvent turn = read_event(INPUT_TYPE_DISPLAY_TRANSFORM);
    dispatch(input, &turn, input_width, input_height);
    printf("%u %u\n", turn.display_transform.transform, warned);
    for (int n = 0; n < 7; ++n) {
        const int types[] = {INPUT_TYPE_TABLET_TOOL_AXES, INPUT_TYPE_EVENT_TIME, INPUT_TYPE_TABLET_TOOL};
        for (int i = 0; i < 3; ++i) {
            struct InputEvent ev = read_event(types[i]);
            dispatch(input, &ev, input_width, input_height);
        }
        struct InputEvent touch = read_event(INPUT_TYPE_TOUCH);
        const struct InputEvent *event = &touch;
        float x = NAN, y = NAN;
        #include "touch.inc"
        MetaVirtualTabletToolState tool = state.tablet_tool;
        assert(tool.x == x && tool.y == y && samples == (unsigned)n + 1);
        assert(tool.pressure * 8 == n + 1);
        printf("%.9g %.9g %u\n", 2 * x, 2 * y, 8u * tool.button1 + 16u * tool.button2);
    }
    assert(getchar() == EOF);
    return 0;
}
