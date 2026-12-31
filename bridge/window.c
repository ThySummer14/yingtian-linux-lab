// A Wayland client in the isolated guest. Report simultaneous contact counts only.
#define _GNU_SOURCE
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>
#include "xdg-shell.h"

static struct wl_compositor *comp;
static struct wl_shm *shm;
static struct xdg_wm_base *wm;
static struct wl_surface *surface;
static struct wl_touch *touch;
static int width, height, active, maximum;
static bool submitted;

static void down(void *ctx, struct wl_touch *t, uint32_t serial, uint32_t tm,
                 struct wl_surface *s, int32_t id, wl_fixed_t x, wl_fixed_t y) {
    if (s != surface) exit(8);
    if (++active > maximum) maximum = active;
}
static void up(void *ctx, struct wl_touch *t, uint32_t serial, uint32_t tm, int32_t id) {
    if (active <= 0) exit(9);
    if (--active == 0) {
        printf("contacts=%d\n", maximum);
        maximum = 0;
    }
}
static void motion(void *ctx, struct wl_touch *t, uint32_t tm, int32_t id, wl_fixed_t x, wl_fixed_t y) {}
static void frame(void *ctx, struct wl_touch *t) {}
static void cancel(void *ctx, struct wl_touch *t) {
    puts("cancelled");
    active = maximum = 0;
}
static const struct wl_touch_listener contacts = {
    .down = down, .up = up, .motion = motion, .frame = frame, .cancel = cancel,
};
static void capabilities(void *ctx, struct wl_seat *seat, uint32_t caps) {
    if (!touch && (caps & WL_SEAT_CAPABILITY_TOUCH)) {
        touch = wl_seat_get_touch(seat);
        wl_touch_add_listener(touch, &contacts, NULL);
        puts("wl_touch=yes");
    }
}
static void seat_name(void *ctx, struct wl_seat *seat, const char *name) {}
static const struct wl_seat_listener seat_events = {.capabilities = capabilities, .name = seat_name};
static void ping(void *ctx, struct xdg_wm_base *w, uint32_t serial) {
    xdg_wm_base_pong(w, serial);
}
static const struct xdg_wm_base_listener shell = {.ping = ping};
static void global(void *ctx, struct wl_registry *r, uint32_t id, const char *name, uint32_t ver) {
    if (strcmp(name, "wl_compositor") == 0)
        comp = wl_registry_bind(r, id, &wl_compositor_interface, 1);
    if (strcmp(name, "wl_shm") == 0)
        shm = wl_registry_bind(r, id, &wl_shm_interface, 1);
    if (strcmp(name, "xdg_wm_base") == 0) {
        wm = wl_registry_bind(r, id, &xdg_wm_base_interface, 1);
        xdg_wm_base_add_listener(wm, &shell, NULL);
    }
    if (strcmp(name, "wl_seat") == 0) {
        struct wl_seat *seat = wl_registry_bind(r, id, &wl_seat_interface, 1);
        wl_seat_add_listener(seat, &seat_events, NULL);
    }
    if (strcmp(name, "zwp_linux_dmabuf_v1") == 0) puts("dmabuf=yes");
}
static void removed(void *ctx, struct wl_registry *r, uint32_t id) {}
static const struct wl_registry_listener registry_events = {.global = global, .global_remove = removed};
static void size(void *ctx, struct xdg_toplevel *win, int32_t w, int32_t h, struct wl_array *states) {
    width = w > 0 ? w : 900;
    height = h > 0 ? h : 600;
}
static void done(void *ctx, struct xdg_toplevel *win) { exit(0); }
static const struct xdg_toplevel_listener top_events = {.configure = size, .close = done};
static void configure(void *ctx, struct xdg_surface *xdg, uint32_t serial) {
    xdg_surface_ack_configure(xdg, serial);
    if (submitted) return;
    if (width < 1 || width > 4096 || height < 1 || height > 4096) exit(4);
    int bytes = width * height * 4;
    int fd = memfd_create("synthetic-window", MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, bytes) != 0) exit(5);
    uint32_t *pixels = mmap(NULL, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (pixels == MAP_FAILED) exit(6);
    for (int i = 0; i < width * height; i++) pixels[i] = 0xFF26C8AB;
    munmap(pixels, bytes);
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, bytes);
    struct wl_buffer *buffer = wl_shm_pool_create_buffer(pool, 0, width, height,
                                                       width * 4, WL_SHM_FORMAT_XRGB8888);
    wl_shm_pool_destroy(pool);
    close(fd);
    wl_surface_attach(surface, buffer, 0, 0);
    wl_surface_damage(surface, 0, 0, width, height);
    wl_surface_commit(surface);
    submitted = true;
    puts("submitted=yes");
}
static const struct xdg_surface_listener surface_events = {.configure = configure};

int main(void) {
    if (getuid() == 0 || access("/lab/guest/window.c", R_OK) != 0) return 90;
    setvbuf(stdout, NULL, _IOLBF, 0);
    struct wl_display *display = wl_display_connect(NULL);
    if (!display) return 1;
    struct wl_registry *reg = wl_display_get_registry(display);
    wl_registry_add_listener(reg, &registry_events, NULL);
    if (wl_display_roundtrip(display) < 0 || !wm || !comp || !shm) return 2;
    surface = wl_compositor_create_surface(comp);
    struct xdg_surface *xdg = xdg_wm_base_get_xdg_surface(wm, surface);
    xdg_surface_add_listener(xdg, &surface_events, NULL);
    struct xdg_toplevel *win = xdg_surface_get_toplevel(xdg);
    xdg_toplevel_add_listener(win, &top_events, NULL);
    xdg_toplevel_set_title(win, "Synthetic contacts");
    xdg_toplevel_set_fullscreen(win, NULL);
    wl_surface_commit(surface);
    while (wl_display_dispatch(display) >= 0) {}
    return 3;
}
