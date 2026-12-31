// Exercise libseat's connection API. Never request an input or graphics device.
#include <libseat.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static void enable(struct libseat *seat, void *data) {
    (void)seat;
    *(bool *)data = true;
}
static void disable(struct libseat *seat, void *data) {
    *(bool *)data = false;
    libseat_disable_seat(seat);
}
int main(void) {
    if (geteuid() == 0 || access("/lab/guest/result.sh", R_OK) != 0) return 90;
    bool enabled = false;
    const struct libseat_seat_listener cb = {
        .enable_seat = enable, .disable_seat = disable,
    };
    struct libseat *seat = libseat_open_seat(&cb, &enabled);
    if (!seat) {
        puts("connected=no");
        return 2;
    }
    if (!enabled) libseat_dispatch(seat, 500);
    printf("connected=yes\nenabled=%s\n", enabled ? "yes" : "no");
    libseat_close_seat(seat);
    return 0;
}
