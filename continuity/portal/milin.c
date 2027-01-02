// Use the same pinned MilinOS functions and host context as the adjacent wire experiment.
#include "context.inc"

_Static_assert(sizeof(struct buf_info) == 100 && sizeof(struct InputEvent) == 20, "wire layout");
_Static_assert(sizeof(anland_device_input_t) == sizeof(struct InputEvent), "input layout");

void check_hello(const uint32_t *ids, int sock, const int *handles) {
    const uint32_t expected[] = {
        CTRL_MSG_PRODUCER_HELLO, CTRL_MSG_SCREEN_INFO,      CTRL_MSG_PICKUP_FDS, CTRL_MSG_FDS_READY, 5,
        DATA_MSG_BUFS_READY,     sizeof(struct screen_info)};
    CHECK(memcmp(ids, expected, sizeof expected) == 0);
    struct ctrl_msg header = {.type = CTRL_MSG_FDS_READY, .size = 0};
    CHECK(send_fds(sock, &header, sizeof header, handles, 5) == 0);
}

void offer_milin(int fd, const int *handles, int count) {
    display_ctx sender = {.data_fd = fd, .stored_count = count};
    for (int i = 0; i < count; ++i) {
        sender.stored_fds[i] = handles[i];
        sender.stored_infos[i] = (struct buf_info){.stride = 4800,
                                                   .width = 1200,
                                                   .height = 800,
                                                   .format = 1,
                                                   .handle_num_fds = 1,
                                                   .handle_num_ints = 2,
                                                   .handle_ints = {i, 91}};
    }
    CHECK(push_dmabufs_internal(&sender) == 0);
}

int receive_milin(int fd, int count, bool local) {
    display_ctx receiver = {.data_fd = fd};
    int result = receive_dmabufs(&receiver);
    if (!local) {
        CHECK(result == -1 && errno == EPROTO && receiver.buf_count == 0);
        CHECK(receiver.buffers.used == sizeof(struct data_msg) && receiver.buffers.fd_count == count);
        for (int i = 0; i < count; ++i)
            close(receiver.buffers.fds[i]);
        return result;
    }
    CHECK(result == 1 && receiver.buf_count == count);
    for (int i = 0; i < count; ++i) {
        CHECK(receiver.dmabuf_infos[i].handle_ints[0] == i && receiver.dmabuf_infos[i].width == 1200);
        close(receiver.dmabuf_fds[i]);
    }
    return result;
}

int receive_done(int fd) {
    display_ctx app = {.fence_fd = fd, .buffer_pending = true};
    int signal = refresh_done(&app);
    CHECK(!app.buffer_pending && !app.fallback);
    return signal;
}

// Each colliding input starts a new isolated stream. Never attach a mixed producer to a desktop.
void classify_input(int fd, int index) {
    display_ctx receiver = {.data_fd = fd};
    struct InputEvent packet;
    CHECK(poll_input_event(&receiver, &packet, 250) == 1);
    if (index < 6) {
        const int action[] = {INPUT_ACTION_DOWN, INPUT_ACTION_DOWN, -1, INPUT_ACTION_MOVE, INPUT_ACTION_UP, -1};
        const int id[] = {7, 11, 0, 7, 11, 0};
        const float x[] = {300, 500, 0, 320, 500, 0}, y[] = {500, 200, 0, 530, 200, 0};
        if (action[index] < 0)
            CHECK(packet.type == INPUT_TYPE_TOUCH_FRAME);
        else
            CHECK(packet.type == INPUT_TYPE_TOUCH && packet.touch.pointer_id == id[index] &&
                  packet.touch.action == action[index] && packet.touch.x == x[index] &&
                  packet.touch.y == y[index]);
    } else {
        const uint32_t names[] = {INPUT_TYPE_TABLET_TOOL, INPUT_TYPE_TABLET_POSITION, INPUT_TYPE_TABLET_TILT,
                                  INPUT_TYPE_TABLET_FRAME};
        CHECK(packet.type == names[index - 6]);
        anland_tablet tablet = {0};
        anland_tablet_sample before = {0}, sample = {0};
        anland_device_input_t typed;
        memcpy(&typed, &packet, sizeof typed);
        CHECK(anland_tablet_feed(&tablet, &typed, &before, &sample) == -1);
    }
}
