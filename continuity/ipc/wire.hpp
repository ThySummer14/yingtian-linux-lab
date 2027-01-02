// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "flow.hpp"
#include <android/hardware_buffer_jni.h>
#include <poll.h>
#include <sys/socket.h>
#include <cstdint>

// Two private, unnamed socket pairs. Only wire carries the upstream display
// protocol. The second channel coordinates the lab's independent checks.
namespace split {
extern int wire, reports;
void close_pair();
void forward_fence(uint32_t step, int fd);

enum Kind : uint32_t { Next, Seen, Replay, Release, Pause, Resume, Stale };
struct Note {
    Kind kind;
    uint32_t step, sequence;
    uint64_t allocation;
};

inline uint64_t id(AHardwareBuffer *b) {
    uint64_t value = 0;
    FLOW_REQUIRE(b && !AHardwareBuffer_getId(b, &value) && value);
    return value;
}
inline void ready(int fd, int timeout_ms) {
    pollfd event{fd, POLLIN, 0};
    int count;
    do count = poll(&event, 1, timeout_ms); while (count < 0 && errno == EINTR);
    FLOW_REQUIRE(count == 1 && (event.revents & POLLIN));
}
inline Note read_note(int timeout_ms = 55000) {
    ready(reports, timeout_ms);
    Note n{};
    FLOW_REQUIRE(recv(reports, &n, sizeof n, MSG_TRUNC) == sizeof n);
    return n;
}
inline void send_note(const Note &n) {
    FLOW_REQUIRE(send(reports, &n, sizeof n, MSG_NOSIGNAL) == sizeof n);
}
inline void confirm(const Note &n) {
    send_note(n);
    auto r = read_note(20000);
    FLOW_REQUIRE(r.kind == n.kind && r.step == n.step && r.sequence == n.sequence &&
                 r.allocation == n.allocation);
}
} // namespace split
