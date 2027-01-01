/* Lab-only events in tests/gsi_drivers_test.c's memory. No Linux input nodes. */
#include <ctype.h>
#define main upstream_main
#include "fixture.c"
#undef main
#include "score.h"

#define ABS_EVENT(k, v) { .type = ABS, .code = (k), .value = (v) }
#define CORNER(slot, x, y) ABS_EVENT(SLOT, slot), ABS_EVENT(ID, 10 + slot), \
    ABS_EVENT(PLACE_X, x), ABS_EVENT(PLACE_Y, y)

int main(int argc, char **argv)
{
    if (argc != 2 || strcmp(argv[1], "tablet") != 0) {
        return upstream_main(argc, argv);
    }
    const char *name = "Xiaomi_Touch_Input_0";
    const int matching = touch_score(name, 1, 1, 1, 3408, 2272, 3408, 2272);
    const int turned = touch_score(name, 1, 1, 1, 2272, 3408, 3408, 2272);
    const int other = touch_score("fixture", 1, 1, 1, 3408, 2272, 3408, 2272);
    const int pen = touch_score("fixture pen", 1, 0, 0, 3408, 2272, 3408, 2272);

    /* Match comparison/guest/gestures.py, with the sensor axes in portrait. */
    opened(TOUCH_FD, EVENTS);
    for (unsigned i = 0; i < 10; i++) {
        slot_ids[i] = -1;
    }
    given_number("/gsi-input/input0", "fd", TOUCH_FD);
    given_number("/gsi-input/input0", "kind", 1);
    given_number("/gsi-input/input0", "x-max", 2271);
    given_number("/gsi-input/input0", "y-max", 3407);
    darwin_gsi_input_init();
    EVENTS(TOUCH_FD, CORNER(0, 0, 0), CORNER(1, 2271, 0),
           CORNER(2, 0, 3407), CORNER(3, 2271, 3407), REPORT);
    POSTED({DOWN, 0, 0, 0}, {DOWN, 1, 65535, 0},
           {DOWN, 2, 0, 65535}, {DOWN, 3, 65535, 65535});
    /* A report was lost. Contact 1 left. The last contact now lies at 1/3 of X. */
    slot_ids[0] = 10;
    slot_ids[2] = 12;
    slot_ids[3] = 13;
    slot_x[1] = 2271;
    slot_x[3] = 757;
    slot_y[2] = slot_y[3] = 3407;
    slot_now = 3;
    EVENTS(TOUCH_FD, DROPPED, ABS_EVENT(PLACE_X, 500), REPORT);
    POSTED({MOVE, 0, 0, 0}, {UP, 1, 65535, 0},
           {MOVE, 2, 0, 65535}, {MOVE, 3, 21845, 65535});
    /* If the sensor cannot be queried after a second loss, no finger stays down. */
    ioctl_error = 22;
    EVENTS(TOUCH_FD, DROPPED, REPORT);
    POSTED({UP, 0, 0, 0}, {UP, 2, 0, 65535}, {UP, 3, 21845, 65535});
    ioctl_error = 0;
    EVENTS(TOUCH_FD, CORNER(0, 1135, 1703), REPORT);
    POSTED({DOWN, 0, 32753, 32757});
    EVENTS(TOUCH_FD, ABS_EVENT(ID, -1), REPORT);
    POSTED({UP, 0, 32753, 32757});
    if (!failures) {
        for (int i = 0; i < 4; i++) {
            printf("tap %u %u\n", touches[i].x, touches[i].y);
        }
        printf("tap %u %u\n", touches[11].x, touches[11].y);
        fflush(stdout);
    }
    fprintf(stderr, "tablet %d %d %d %d %u %s\n",
            matching, turned, other, pen, touches_seen, failures ? "FAILED" : "ok");
    _exit(failures != 0);
}
