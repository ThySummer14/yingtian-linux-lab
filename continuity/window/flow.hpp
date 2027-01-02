// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <android/hardware_buffer.h>
#include <android/log.h>
#include <unistd.h>

// All state belongs to a single invocation in an isolated instrumentation process.
namespace flow {
extern int setup, channel;
extern bool direct, copy;
extern unsigned width, height;
void post(unsigned step, AHardwareBuffer *source);
[[noreturn]] inline void stop(int unit, int line) {
    __android_log_print(ANDROID_LOG_ERROR, "YingFrame", "stop %d %d", unit, line);
    _exit(3);
}
} // namespace flow
#define FLOW_REQUIRE(test)                                                                                   \
    do {                                                                                                     \
        if (!(test))                                                                                         \
            flow::stop(FLOW_UNIT, __LINE__);                                                                 \
    } while (0)
