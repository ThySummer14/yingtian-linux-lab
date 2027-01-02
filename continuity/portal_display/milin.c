// Use the sibling test's host context with the original pinned transfer functions.
#include "context.inc"

typedef uint64_t eventfd_t;
static int eventfd_write(int fd, eventfd_t count) {
    // Only one selection at a time. A pipe models the 8-byte wakeup, not eventfd counters.
    return write(fd, &count, sizeof count) == sizeof count ? 0 : -1;
}
static void try_exit_fallback(display_ctx *ctx) {
    (void)ctx;
} // no broker to reconnect
#include "select.inc"

void *milin_manifest(int from, int to, int n, const struct buf_info *in, const int *handles,
                     struct buf_info *received, int *copies) {
    CHECK(n > 0 && n <= MAX_BUFS);
    display_ctx wm = {.data_fd = to}, *app = calloc(1, sizeof *app);
    CHECK(app);
    app->data_fd = from;
    app->stored_count = n;
    memcpy(app->stored_infos, in, sizeof(*in) * n);
    memcpy(app->stored_fds, handles, sizeof(int) * n);
    CHECK(push_dmabufs_internal(app) == 0);
    CHECK(receive_dmabufs(&wm) == 1 && wm.buf_count == n && wm.buffers.fd_count == 0);
    memcpy(received, wm.dmabuf_infos, n * sizeof(*received));
    memcpy(copies, wm.dmabuf_fds, n * sizeof(int));
    app->data_fd = -1;
    return app; // FD owners stay with the caller. Keep this consumer across select and refresh_done.
}

bool milin_select(void *consumer, int wake, uint32_t *page, int index, bool fallback) {
    display_ctx *app = consumer;
    CHECK(app && !app->buffer_pending);
    app->buf_ready_efd = wake;
    app->shm_ptr = page;
    app->fallback = fallback;
    return select_dmabuf(app, index) == 0 && app->buffer_pending && !app->fallback;
}

// Negative control. A bare Portal completion goes straight to the Milin reader, with no bridge.
int milin_raw_completion(void *consumer, int fd) {
    display_ctx *app = consumer;
    CHECK(app && app->buffer_pending);
    app->fence_fd = fd;
    int result = refresh_done(app);
    CHECK(!app->buffer_pending && !app->fallback);
    app->fence_fd = -1;
    return result;
}

// Takes ownership of one already signalled pipe end. The Milin receiver gets a fresh FD.
int milin_finish(void *consumer, int from, int to, int signal) {
    display_ctx wm = {.fence_fd = from, .pending_render_fence = -1};
    display_ctx *app = consumer;
    CHECK(app && app->buffer_pending);
    app->fence_fd = to;
    set_render_fence(&wm, signal);
    CHECK(trigger_refresh(&wm) == 0 && wm.pending_render_fence == -1);
    CHECK(fcntl(signal, F_GETFD) == -1 && errno == EBADF);
    int copy = refresh_done(app);
    CHECK(copy >= 0 && !app->buffer_pending && !app->fallback);
    app->fence_fd = -1;
    return copy;
}
