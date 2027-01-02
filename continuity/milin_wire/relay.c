// SPDX-License-Identifier: GPL-3.0-only
// Host controls for selected, pinned v1.0 C functions. Only anonymous local channels.
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/types.h>
#include <sys/uio.h>
#include <time.h>
#include <unistd.h>
#include "anland_tablet.h"

#if defined(__APPLE__) && !defined(MSG_CMSG_CLOEXEC)
#define MSG_CMSG_CLOEXEC 0  // Darwin: these controls do not test exec inheritance.
#endif
#define CHECK(x) do { if (!(x)) { fprintf(stderr, "control failed at line %d\n", __LINE__); exit(1); } } while (0)

#include "record.inc"

// The two components run separately in the product. Keep only the fields used
// by the extracted functions, and instantiate a distinct context at each end.
typedef struct {
    struct handshake_record buffers;
    struct buf_info stored_infos[MAX_BUFS], dmabuf_infos[MAX_BUFS];
    int stored_fds[MAX_BUFS], dmabuf_fds[MAX_BUFS], stored_count, buf_count;
    int data_fd, fence_fd, pending_render_fence;
    bool fallback, buffer_pending, data_needs_lock;
    pthread_mutex_t data_lock;
    unsigned char *input_bytes;
    size_t input_size, input_used;
    int input_kind, input_fds[64], input_fd_count;
    int64_t input_deadline;
    uint32_t refresh;
} display_ctx;

static void enter_fallback(display_ctx *ctx) { ctx->fallback = true; }
#include "transport.inc"

static unsigned checked, delayed, touches, pen_frames, pen_releases;

static bool ready(int fd) {
    struct pollfd p = {.fd = fd, .events = POLLIN};
    return poll(&p, 1, 0) == 1 && (p.revents & POLLIN);
}

static void closed(int fd) {
    CHECK(fcntl(fd, F_GETFD) == -1 && errno == EBADF);
}

// Synthetic linear RGBA. Check every padding byte and never treat a regular
// file or pipe as an actual dma-buf or sync_file.
static void frames(display_ctx *app, display_ctx *wm, int portrait) {
    const unsigned w = portrait ? 3 : 5, h = portrait ? 5 : 3;
    const unsigned stride = portrait ? 16 : 32;
    const int offset = 16;
    unsigned char pixels[128], actual[128];
    memset(pixels, 0xa5, sizeof pixels);
    app->stored_count = 2;
    for (int i = 0; i < 2; ++i) {
        char path[] = "synthetic.XXXXXX";
        int fd = mkstemp(path);
        CHECK(fd >= 0 && unlink(path) == 0);
        CHECK(write(fd, pixels, sizeof pixels) == sizeof pixels);
        app->stored_fds[i] = fd;
        app->stored_infos[i] = (struct buf_info){
            .width = w, .height = h, .format = 1, .stride = stride, .offset = offset,
            .handle_num_fds = 1, .handle_num_ints = 2, .handle_ints = {i, -7},
        };
    }
    CHECK(push_dmabufs_internal(app) == 0 && receive_dmabufs(wm) == 1);
    CHECK(wm->buf_count == 2 && wm->buffers.fd_count == 0 && !app->fallback);
    CHECK(!memcmp(app->stored_infos, wm->dmabuf_infos, sizeof(struct buf_info) * 2));
    for (int frame = 0; frame < 6; ++frame) {
        int slot = frame % 2;
        int dst = wm->dmabuf_fds[slot], src = app->stored_fds[slot];
        CHECK(dst != src && wm->dmabuf_infos[slot].handle_ints[0] == slot);
        for (unsigned y = 0; y < h; ++y) {
            unsigned at = offset + y * stride;
            for (unsigned x = 0; x < 4 * w; ++x)
                pixels[at + x] = (unsigned char)(frame * 31 + y * 7 + x);
            CHECK(pwrite(dst, pixels + at, 4 * w, at) == (ssize_t)(4 * w));
        }
        int signal[2];
        CHECK(pipe(signal) == 0);
        set_render_fence(wm, signal[0]);
        app->buffer_pending = true;
        CHECK(trigger_refresh(wm) == 0 && wm->pending_render_fence == -1);
        closed(signal[0]);
        int copy = refresh_done(app);
        CHECK(copy >= 0 && !app->buffer_pending && !app->fallback);
        CHECK(!ready(copy));  // A handoff message is not GPU completion.
        ++delayed;
        CHECK(write(signal[1], "!", 1) == 1 && ready(copy));
        CHECK(pread(src, actual, sizeof actual, 0) == sizeof actual && !memcmp(actual, pixels, sizeof pixels));
        ++checked;
        close(copy);
        close(signal[1]);
    }
    for (int i = 0; i < 2; ++i) {
        close(wm->dmabuf_fds[i]);
        close(app->stored_fds[i]);
    }
}

static void no_fence_and_fallback(display_ctx *app, display_ctx *wm) {
    app->buffer_pending = true;
    CHECK(trigger_refresh(wm) == 0 && ready(app->fence_fd));
    CHECK(refresh_done(app) == -1 && !app->buffer_pending && !app->fallback);
    int f[2];
    CHECK(pipe(f) == 0);
    set_render_fence(wm, f[0]);
    set_render_fence(wm, f[1]);
    closed(f[0]);
    wm->fallback = true;
    CHECK(trigger_refresh(wm) == 0 && wm->pending_render_fence == -1 && !ready(app->fence_fd));
    closed(f[1]);
}

static void input(display_ctx *app, display_ctx *wm) {
    struct InputEvent event;
    struct data_msg hdr = {.type = DATA_MSG_INPUT_EVENT, .size = sizeof event};
    CHECK(send_all(app->data_fd, &hdr, 3) == 0);
    CHECK(poll_input_event(wm, &event, 0) == 0 && input_header_pending(wm));
    struct InputEvent move = {.type = INPUT_TYPE_TOUCH, .touch = {INPUT_ACTION_MOVE, 1.5f, 2, 7}};
    CHECK(send_all(app->data_fd, ((unsigned char *)&hdr) + 3, sizeof hdr - 3) == 0);
    CHECK(send_all(app->data_fd, &move, sizeof move) == 0);
    CHECK(poll_input_event(wm, &event, 100) == 1 && !input_header_pending(wm));
    CHECK(!memcmp(&event, &move, sizeof event));

    // Five active touch IDs, then five releases, each group followed by a frame.
    for (int phase = 0; phase < 2; ++phase) {
        for (int i = 0; i <= 5; ++i) {
            struct InputEvent tx = {.type = INPUT_TYPE_TOUCH_FRAME};
            if (i < 5)
                tx = (struct InputEvent){.type = INPUT_TYPE_TOUCH, .touch = {
                    phase ? INPUT_ACTION_UP : INPUT_ACTION_DOWN, (float)i, 2, i + 11}};
            CHECK(push_input_event(app, &tx) == 0 && poll_input_event(wm, &event, 100) == 1);
            CHECK(!memcmp(&tx, &event, sizeof tx));
            if (event.type == INPUT_TYPE_TOUCH) ++touches;
        }
    }

    const struct InputEvent pen[] = {
        {.type = INPUT_TYPE_TABLET_TOOL, .tablet_tool = {9, TABLET_TOOL_PEN, TABLET_CAP_PRESSURE | TABLET_CAP_TILT, 17}},
        {.type = INPUT_TYPE_TABLET_POSITION, .tablet_position = {9, 2, 1, .75f}},
        {.type = INPUT_TYPE_TABLET_TILT, .tablet_tilt = {9, -20, 30, 0}},
        {.type = INPUT_TYPE_TABLET_FRAME, .tablet_frame = {9, TABLET_FLAG_PROXIMITY | TABLET_FLAG_TIP_DOWN, 0, 234}},
    };
    anland_tablet tablet = {0};
    anland_tablet_sample before = {0}, sample = {0};
    anland_device_input_t typed;
    for (int i = 0; i < 4; ++i) {
        CHECK(push_input_event(app, &pen[i]) == 0 && poll_input_event(wm, &event, 100) == 1);
        memcpy(&typed, &event, sizeof typed);
        CHECK(anland_tablet_feed(&tablet, &typed, &before, &sample) == (i == 3));
        if (i < 3) CHECK(!sample.flags && !sample.pressure);
    }
    CHECK(sample.pressure == .75f && sample.tilt_x == -20 && sample.tilt_y == 30);
    ++pen_frames;
    unsigned cursor = 0;
    CHECK(anland_tablet_release_next(&tablet, &cursor, &before, &sample) == 1);
    CHECK(sample.flags == TABLET_FLAG_CANCELED && !sample.pressure && !sample.buttons);
    ++pen_releases;
    CHECK(anland_tablet_release_next(&tablet, &cursor, &before, &sample) == 0);
    CHECK(anland_tablet_feed(&tablet, &typed, &before, &sample) == -1);
}

// Exercise just the original acquire wait block without Android, Tracy or
// timing telemetry. Keep the real poll timeout and record its return value.
static int wait_result;
static int record_poll(struct pollfd *fd, nfds_t count, int timeout) {
    wait_result = poll(fd, count, timeout);
    return wait_result;
}

static int acquire_wait(int acqfence) {
#define poll record_poll
#define TracyCZoneN(...)
#define TracyCZoneEnd(...)
#define monotonic_now_ns() 0U
#define pacing_add(...) ((void)0)
#include "acquire.inc"
#undef pacing_add
#undef monotonic_now_ns
#undef TracyCZoneEnd
#undef TracyCZoneN
#undef poll
    return wait_result;
}

static void acquisition(void) {
    for (int signaled = 0; signaled <= 1; ++signaled) {
        int gate[2];
        CHECK(pipe(gate) == 0);
        if (signaled) CHECK(write(gate[1], "!", 1) == 1);
        wait_result = -2;
        CHECK(acquire_wait(gate[0]) == signaled);
        closed(gate[0]);
        close(gate[1]);
    }
}

static void old_header(void) {
    // The unmodified Anland upstream uses 28 bytes per record. The pinned
    // MilinOS receiver must decline this layout before accepting a slot.
    int stream[2];
    CHECK(socketpair(AF_UNIX, SOCK_STREAM, 0, stream) == 0);
    display_ctx wm = {.data_fd = stream[1]};
    struct data_msg hdr = {.type = DATA_MSG_BUFS_READY, .size = 28};
    int handles[2];
    CHECK(pipe(handles) == 0);
    struct buf_info legacy = {.stride = 32, .width = 5, .height = 3, .format = 1};
    CHECK(send_fds(stream[0], &hdr, sizeof hdr, handles, 1) == 0);
    CHECK(send_all(stream[0], &legacy, hdr.size) == 0);
    CHECK(receive_dmabufs(&wm) == -1 && errno == EPROTO && wm.buf_count == 0);
    CHECK(wm.buffers.fd_count == 1 && wm.buffers.used == sizeof hdr);
    close(wm.buffers.fds[0]);
    close(handles[0]);
    close(handles[1]);
    close(stream[0]);
    close(stream[1]);
}

int main(void) {
    old_header();
    puts("legacy_declined");
    acquisition();
    puts("acquire_closed_after_timeout_and_signal");
    for (int portrait = 0; portrait < 2; ++portrait) {
        int data[2], fence[2];
        CHECK(socketpair(AF_UNIX, SOCK_STREAM, 0, data) == 0);
        CHECK(socketpair(AF_UNIX, SOCK_STREAM, 0, fence) == 0);
        display_ctx app = {.data_fd = data[0], .fence_fd = fence[0]};
        display_ctx wm = {.data_fd = data[1], .fence_fd = fence[1], .pending_render_fence = -1};
        frames(&app, &wm, portrait);
        input(&app, &wm);
        no_fence_and_fallback(&app, &wm);
        CHECK(!wm.input_bytes);
        for (int i = 0; i < 2; ++i) { close(data[i]); close(fence[i]); }
        puts(portrait ? "portrait" : "landscape");
    }
    printf("%u %u %u %u %u\n", checked, delayed, touches, pen_frames, pen_releases);
}
