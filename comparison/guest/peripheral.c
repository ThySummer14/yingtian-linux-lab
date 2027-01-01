/* Observe real libinput decisions on a synthetic device passed in by the guest. */
#include <errno.h>
#include <fcntl.h>
#include <libinput.h>
#include <linux/input.h>
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static int open_node(const char *path, int flags, void *data) {
    int fd = open(path, flags);
    return fd < 0 ? -errno : fd;
}

static void close_node(int fd, void *data) {
    close(fd);
}

int main(int argc, char **argv) {
    const struct libinput_interface iface = {
        .open_restricted = open_node, .close_restricted = close_node
    };
    if (argc != 2 || strncmp(argv[1], "/dev/input/event", 16) != 0)
        return 2;
    struct input_absinfo abs = {0};
    int fd = open(argv[1], O_RDONLY | O_CLOEXEC);
    int res = ioctl(fd, EVIOCGABS(ABS_MT_PRESSURE), &abs) == 0 ? abs.resolution : -1;
    close(fd);
    struct libinput *li = libinput_path_create_context(&iface, NULL);
    if (!li)
        return 3;
    struct libinput_device *device = libinput_path_add_device(li, argv[1]);
    printf("%d %d %d %d\n", res, !!device,
           device && libinput_device_has_capability(device, LIBINPUT_DEVICE_CAP_POINTER),
           device && libinput_device_has_capability(device, LIBINPUT_DEVICE_CAP_TABLET_TOOL));
    fflush(stdout);
    int moved = 0, scrolled = 0, tip = 0, lift = 0, low = 0, high = 0;
    struct pollfd fds[] = {{libinput_get_fd(li), POLLIN, 0}, {0, POLLIN, 0}};
    for (;;) {
        if (poll(fds, 2, 3000) <= 0 || libinput_dispatch(li))
            return 4;
        struct libinput_event *ev;
        while ((ev = libinput_get_event(li))) {
            enum libinput_event_type t = libinput_event_get_type(ev);
            if (t == LIBINPUT_EVENT_POINTER_MOTION) {
                struct libinput_event_pointer *p = libinput_event_get_pointer_event(ev);
                moved |= libinput_event_pointer_get_dx_unaccelerated(p) != 0 ||
                         libinput_event_pointer_get_dy_unaccelerated(p) != 0;
            } else if (t == LIBINPUT_EVENT_POINTER_SCROLL_FINGER) {
                struct libinput_event_pointer *p = libinput_event_get_pointer_event(ev);
                if (libinput_event_pointer_has_axis(p, LIBINPUT_POINTER_AXIS_SCROLL_VERTICAL))
                    scrolled |= libinput_event_pointer_get_scroll_value(p, LIBINPUT_POINTER_AXIS_SCROLL_VERTICAL) != 0;
            } else if (t == LIBINPUT_EVENT_TABLET_TOOL_TIP || t == LIBINPUT_EVENT_TABLET_TOOL_AXIS) {
                struct libinput_event_tablet_tool *p = libinput_event_get_tablet_tool_event(ev);
                double value = libinput_event_tablet_tool_get_pressure(p);
                low |= value > 0 && value < 0.45;
                high |= value > 0.55;
                if (t == LIBINPUT_EVENT_TABLET_TOOL_TIP) {
                    tip |= libinput_event_tablet_tool_get_tip_state(p) == LIBINPUT_TABLET_TOOL_TIP_DOWN;
                    lift |= libinput_event_tablet_tool_get_tip_state(p) == LIBINPUT_TABLET_TOOL_TIP_UP;
                }
            }
            libinput_event_destroy(ev);
        }
        if (fds[1].revents)
            break;
    }
    printf("%d %d %d %d %d %d\n", moved, scrolled, tip, lift, low, high);
    libinput_unref(li);
    return 0;
}
