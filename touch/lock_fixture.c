// One lock on the lab's own disposable single-output compositor. No PAM or passwords.
#define _GNU_SOURCE
#include <errno.h>
#include <poll.h>
#include <pwd.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>
#include "ext-session-lock.h"
#include "lock-notify.h"

static struct wl_compositor *comp;
static struct wl_output *output;
static struct wl_shm *shm;
static struct wl_surface *surface;
static struct ext_session_lock_manager_v1 *manager;
static struct hyprland_lock_notifier_v1 *notifier;
static bool locked, rendered;

static bool contains(const char *path, const char *word) {
    FILE *f = fopen(path, "r");
    if (!f) return false;
    char buf[256];
    bool found = false;
    while (fscanf(f, "%255s", buf) == 1)
        if (strcmp(buf, word) == 0) found = true;
    fclose(f);
    return found;
}

static void global(void *data, struct wl_registry *r, uint32_t id, const char *name, uint32_t version) {
    if (strcmp(name, "wl_compositor") == 0)
        comp = wl_registry_bind(r, id, &wl_compositor_interface, 1);
    if (strcmp(name, "wl_shm") == 0)
        shm = wl_registry_bind(r, id, &wl_shm_interface, 1);
    if (strcmp(name, "wl_output") == 0) {
        if (output) exit(4);
        output = wl_registry_bind(r, id, &wl_output_interface, 1);
    }
    if (strcmp(name, "ext_session_lock_manager_v1") == 0)
        manager = wl_registry_bind(r, id, &ext_session_lock_manager_v1_interface, 1);
    if (strcmp(name, "hyprland_lock_notifier_v1") == 0)
        notifier = wl_registry_bind(r, id, &hyprland_lock_notifier_v1_interface, 1);
}
static void removed(void *data, struct wl_registry *r, uint32_t id) {}
static const struct wl_registry_listener registry_events = {.global = global, .global_remove = removed};

static void got_lock(void *data, struct ext_session_lock_v1 *lock) { locked = true; }
static void finished(void *data, struct ext_session_lock_v1 *lock) { exit(5); }
static const struct ext_session_lock_v1_listener lock_events = {.locked = got_lock, .finished = finished};

static void drawn(void *data, struct wl_callback *cb, uint32_t time) {
    wl_callback_destroy(cb);
    rendered = true;
}
static const struct wl_callback_listener frame = {.done = drawn};

static void configure(void *data, struct ext_session_lock_surface_v1 *role,
                      uint32_t serial, uint32_t w, uint32_t h) {
    if (!w || !h || w > 4096 || h > 4096) exit(6);
    int len = (int)(w * h * 4);
    int fd = memfd_create("lab-lock", MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, len) < 0) exit(7);
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, len);
    // A newly truncated anonymous file is black. XRGB makes it opaque.
    struct wl_buffer *buf = wl_shm_pool_create_buffer(pool, 0, w, h, w * 4, WL_SHM_FORMAT_XRGB8888);
    wl_shm_pool_destroy(pool);
    close(fd);
    ext_session_lock_surface_v1_ack_configure(role, serial);
    wl_surface_attach(surface, buf, 0, 0);
    wl_surface_damage(surface, 0, 0, (int)w, (int)h);
    wl_callback_add_listener(wl_surface_frame(surface), &frame, NULL);
    wl_surface_commit(surface);
    wl_buffer_destroy(buf);
}
static const struct ext_session_lock_surface_v1_listener role_events = {.configure = configure};

static void changed_locked(void *data, struct hyprland_lock_notification_v1 *notif) {
    if (locked) exit(14);
    locked = true;
    putchar('L');
}
static void changed_unlocked(void *data, struct hyprland_lock_notification_v1 *notif) {
    if (!locked) exit(15);
    locked = false;
    putchar('U');
}
static const struct hyprland_lock_notification_v1_listener state_events = {
    .locked = changed_locked, .unlocked = changed_unlocked,
};

enum { DISPLAY_GONE = 256 };

static int next_command(struct wl_display *d) {
    for (;;) {
        struct pollfd fds[] = {{wl_display_get_fd(d), POLLIN, 0}, {STDIN_FILENO, POLLIN, 0}};
        if (wl_display_flush(d) < 0 || poll(fds, 2, 12000) <= 0) return EOF;
        if (fds[0].revents & POLLHUP) return DISPLAY_GONE;
        if (fds[0].revents && wl_display_dispatch(d) < 0) {
            int error = wl_display_get_error(d);
            return error == EPIPE || error == ECONNRESET ? DISPLAY_GONE : EOF;
        }
        if (fds[1].revents) return getchar();
    }
}

static int watch(struct wl_display *d) {
    if (!notifier) return 13;
    setvbuf(stdout, NULL, _IONBF, 0);
    struct hyprland_lock_notification_v1 *notif = hyprland_lock_notifier_v1_get_lock_notification(notifier);
    hyprland_lock_notification_v1_add_listener(notif, &state_events, NULL);
    // No initial "unlocked" event exists. Finish the subscription round trip first.
    if (wl_display_roundtrip(d) < 0) return 16;
    putchar('S');
    int command = next_command(d);
    if (command == DISPLAY_GONE) {
        putchar('D');
        wl_display_disconnect(d);
        return 0;
    }
    if (command != 'Q') return 17;
    hyprland_lock_notification_v1_destroy(notif);
    hyprland_lock_notifier_v1_destroy(notifier);
    wl_display_disconnect(d);
    return 0;
}

int main(int argc, char **argv) {
    const char *runtime = getenv("XDG_RUNTIME_DIR");
    bool observing = argc == 2 && !strcmp(argv[1], "watch");
    const struct passwd *user = getpwuid(getuid());
    if (!user || !runtime || getuid() == 0 ||
        !((getuid() == 65534 && !strcmp(runtime, "/run/lab")) ||
          (observing && !strcmp(user->pw_name, "observer") && !strcmp(runtime, "/run/observer"))) ||
        !(contains("/proc/cmdline", "phase=session") || contains("/proc/cmdline", "phase=resume")) ||
        !contains("/proc/cmdline", "yingtian_lab=1") ||
        !contains("/sys/block/vda/serial", "lab-arch") || !contains("/sys/block/vdb/serial", "lab-input") ||
        access("/lab/guest/lock_fixture.c", R_OK) != 0) return 2;
    alarm(30);
    struct wl_display *d = wl_display_connect(NULL);
    if (!d) return 3;
    struct wl_registry *r = wl_display_get_registry(d);
    wl_registry_add_listener(r, &registry_events, NULL);
    if (wl_display_roundtrip(d) < 0 || !output) return 4;
    if (observing) return watch(d);
    if (argc != 1 || !manager || !comp || !shm) return 4;
    struct ext_session_lock_v1 *lock = ext_session_lock_manager_v1_lock(manager);
    ext_session_lock_v1_add_listener(lock, &lock_events, NULL);
    surface = wl_compositor_create_surface(comp);
    struct ext_session_lock_surface_v1 *role = ext_session_lock_v1_get_lock_surface(lock, surface, output);
    ext_session_lock_surface_v1_add_listener(role, &role_events, NULL);
    while (!locked || !rendered)
        if (wl_display_dispatch(d) < 0) return 8;
    puts("locked+frame");
    fflush(stdout);
    // Only this client's own lock can be released. The test supervisor owns stdin.
    if (next_command(d) != 'R') return 11;
    ext_session_lock_v1_unlock_and_destroy(lock);
    ext_session_lock_surface_v1_destroy(role);
    wl_surface_destroy(surface);
    if (wl_display_roundtrip(d) < 0) return 12;
    puts("release-roundtrip");
    wl_display_disconnect(d);
    return 0;
}
