// SPDX-License-Identifier: GPL-3.0-only
// A synthetic byte fixture, not one transport message. Compile each role separately.
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include "common/protocol.h"

#define CHECK(x) _Static_assert((x), #x)
CHECK(__BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__);
CHECK(sizeof(void *) == 8);
CHECK(sizeof(struct ctrl_msg) == 8 && sizeof(struct data_msg) == 8);
CHECK(sizeof(struct screen_info) == 16 && MAX_BUFS == 8);
CHECK(sizeof(struct InputEvent) == 20 && offsetof(struct InputEvent, touch.pointer_id) == 16);
CHECK(offsetof(struct buf_info, modifier) == 16 && offsetof(struct buf_info, offset) == 24);
CHECK(offsetof(struct InputEvent, tablet_position.pressure) == 16);
CHECK(offsetof(struct InputEvent, tablet_tilt.distance) == 16);
CHECK(offsetof(struct InputEvent, tablet_frame.time_msec) == 16);

#if defined(PRODUCER)
#include "libdisplay_producer/anland_device.h"
CHECK(sizeof(anland_device_input_t) == sizeof(struct InputEvent));
CHECK(sizeof(anland_device_fb_t) == 112 && offsetof(anland_device_fb_t, modifier) == 24);
CHECK(offsetof(anland_device_fb_t, handle_ints) == 44);
CHECK(ANLAND_DEVICE_IN_TABLET_FRAME == INPUT_TYPE_TABLET_FRAME);
#elif defined(CONSUMER)
#include "libdisplay_consumer/display_consumer.h"
#elif defined(DAEMON)
#include "libdisplay_daemon/display_daemon.h"
CHECK(sizeof(struct alloc_req) == 20 && sizeof(struct alloc_reply) == 540);
CHECK(ANLAND_ALLOC_REPLY_INTS == 64 && CTRL_MSG_ALLOC_REQUEST == 12 && CTRL_MSG_ALLOC_REPLY == 13);
#elif !defined(UPSTREAM)
#error select one role
#endif

#ifdef UPSTREAM
CHECK(sizeof(struct buf_info) == 28);
#else
CHECK(sizeof(struct buf_info) == 100 && offsetof(struct buf_info, handle_ints) == 36);
CHECK(sizeof(struct buf_handle_meta) == 76 && offsetof(struct buf_handle_meta, ints) == 12);
#endif

struct __attribute__((packed)) fixture {
    uint32_t codes[10];
    struct screen_info screen;
    struct buf_info slot;
#ifndef UPSTREAM
    struct buf_handle_meta extra;
#endif
    struct InputEvent events[6];
};

#ifdef __ANDROID__
__attribute__((used, section(".milin")))
#endif
static const struct fixture sample = {
    .codes = {
        CTRL_MSG_SCREEN_INFO, DATA_MSG_BUF_READY, DATA_MSG_REFRESH_DONE,
        DATA_MSG_INPUT_EVENT, DATA_MSG_BUFS_READY, MAX_BUFS,
#ifndef UPSTREAM
        CTRL_MSG_CAPABILITIES, ANLAND_CAP_HANDLE_META, DATA_MSG_BUF_HANDLE_META, ANLAND_MAX_HANDLE_INTS,
#endif
    },
    .screen = {5, 3, 1, 120000},
    .slot = {
        .stride = 32, .width = 5, .height = 3, .format = 1,
        .modifier = UINT64_C(0x0102030405060708), .offset = 16,
#ifndef UPSTREAM
        .handle_num_fds = 1, .handle_num_ints = 2, .handle_ints = {-7, 11},
#endif
    },
#ifndef UPSTREAM
    .extra = {.buffer_index = 1, .num_fds = 1, .num_ints = 2, .ints = {-7, 11}},
#endif
    .events = {
        {.type = INPUT_TYPE_TOUCH, .touch = {INPUT_ACTION_MOVE, 1.5f, 2.f, 7}},
        {.type = INPUT_TYPE_TOUCH_FRAME},
        {.type = INPUT_TYPE_TABLET_TOOL, .tablet_tool = {9, TABLET_TOOL_PEN, TABLET_CAP_PRESSURE | TABLET_CAP_TILT, 17}},
        {.type = INPUT_TYPE_TABLET_POSITION, .tablet_position = {9, 2.f, 1.f, .75f}},
        {.type = INPUT_TYPE_TABLET_TILT, .tablet_tilt = {9, -20.f, 30.f, 0.f}},
        {.type = INPUT_TYPE_TABLET_FRAME, .tablet_frame = {9, TABLET_FLAG_PROXIMITY | TABLET_FLAG_TIP_DOWN, 0, 234}},
    },
};

#ifndef __ANDROID__
int main(void) {
    return fwrite(&sample, sizeof sample, 1, stdout) == 1 ? 0 : 1;
}
#endif
