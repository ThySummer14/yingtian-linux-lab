// SPDX-License-Identifier: GPL-3.0-or-later
// A synthetic client in the same test process as the app. No network or user data.
#define FLOW_UNIT 1
#include "flow.hpp"
#include <android/hardware_buffer_jni.h>
#include <array>
#include <chrono>
#include <condition_variable>
#include <mutex>
#include <thread>
#include <jni.h>
#include "gpud.h"
#include "launcher.inc"

namespace flow {
int setup = -1, channel = -1;
bool direct = false, copy = false;
unsigned width = 0, height = 0;
constexpr uint64_t required =
    AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE | AHARDWAREBUFFER_USAGE_COMPOSER_OVERLAY;

// A thread-local GLES context on the producer performs the optional texture pass.
AHardwareBuffer *transfer(AHardwareBuffer *);
static struct Link {
    std::thread worker;
    std::mutex mutex;
    std::condition_variable changed;
    unsigned requested = 0, posted = 0, taken = 0, released = 0, copied = 0;
    bool started = false, complete = false, joined = false;
    std::array<AHardwareBuffer *, 4> buffers{};
} link;

static void run() {
    int hello[2], data[2];
    for (auto pair : {hello, data})
        FLOW_REQUIRE(socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, pair) == 0);
    setup = hello[1];
    channel = data[1];
    constexpr size_t bytes = 256u << 20;
    int fd = ASharedMemory_create("window-lab", bytes);
    FLOW_REQUIRE(fd >= 0);
    void *ram = mmap(nullptr, bytes, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    FLOW_REQUIRE(ram != MAP_FAILED);
    std::thread service([&] { FLOW_REQUIRE(reims_run(fd, ram, 0x80000000, bytes, 1, width, height) == 0); });
    send_commands(hello, data);
    service.join();
    FLOW_REQUIRE(close(setup) == 0 && close(channel) == 0);
    FLOW_REQUIRE(munmap(ram, bytes) == 0 && close(fd) == 0);
    std::lock_guard<std::mutex> hold(link.mutex);
    link.complete = true;
    link.changed.notify_all();
}

void post(unsigned step, AHardwareBuffer *source) {
    AHardwareBuffer_Desc desc{};
    AHardwareBuffer_describe(source, &desc);
    FLOW_REQUIRE(desc.width == width && desc.height == height && desc.layers == 1);
    FLOW_REQUIRE(desc.usage & AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE);
    FLOW_REQUIRE(!(desc.usage & AHARDWAREBUFFER_USAGE_PROTECTED_CONTENT));
    uint64_t origin = 0, delivered = 0;
    FLOW_REQUIRE(AHardwareBuffer_getId(source, &origin) == 0);
    AHardwareBuffer *out = source;
    if (copy) {
        out = transfer(source);
        FLOW_REQUIRE(out && out != source);
        AHardwareBuffer_describe(out, &desc);
    } else {
        AHardwareBuffer_acquire(source);
    }
    FLOW_REQUIRE(desc.width == width && desc.height == height && desc.layers == 1);
    FLOW_REQUIRE(desc.format == AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM);
    FLOW_REQUIRE((desc.usage & required) == required);

    FLOW_REQUIRE(AHardwareBuffer_getId(out, &delivered) == 0 && (origin == delivered) == !copy);
    std::unique_lock<std::mutex> hold(link.mutex);
    FLOW_REQUIRE(step == link.posted + 1 && step <= 4);
    FLOW_REQUIRE(
        link.changed.wait_for(hold, std::chrono::seconds(20), [step] { return link.requested == step; }));
    FLOW_REQUIRE(link.taken + 1 == step && link.released == (step >= 2 ? step - 2 : 0));
    for (auto b : link.buffers) {
        if (b) {
            // Two imports can wrap one allocation in different native pointers.
            uint64_t held = 0;
            FLOW_REQUIRE(AHardwareBuffer_getId(b, &held) == 0 && held != delivered);
        }
    }
    link.buffers[step - 1] = out;
    link.posted = step;
    link.copied += copy;
    link.changed.notify_all();
    // Only let the display host acknowledge its preceding buffer after
    // SurfaceControl has released it. The last frame needs an explicit detach.
    // Frame two may remain held across four orientation changes. Allow for all
    // framework transactions and pixel checks without weakening their timeouts.
    const auto deadline = std::chrono::seconds(step == 2 ? 150 : 55);
    FLOW_REQUIRE(link.changed.wait_for(hold, deadline, [step] {
        return link.taken == step &&
               (step == 4 ? link.released == 4 : link.requested == step + 1 && link.released == step - 1);
    }));
}
} // namespace flow

#define APP(name) Java_lab_yingtian_window_Check_##name
extern "C" JNIEXPORT jboolean JNICALL APP(begin)(JNIEnv *, jclass, jboolean direct, jboolean copy, jint w,
                                                 jint h) {
    auto &state = flow::link;
    std::lock_guard<std::mutex> hold(state.mutex);
    if (state.started)
        return false;
    if (!((w == 320 && h == 192) || (w == 3408 && h == 2272) || (w == 2272 && h == 3408)))
        return false;
    flow::width = w;
    flow::height = h;
    flow::direct = direct;
    flow::copy = copy;
    state.started = true;
    state.worker = std::thread(flow::run);
    return true;
}

extern "C" JNIEXPORT jobject JNICALL APP(take)(JNIEnv *env, jclass, jint index) {
    auto &state = flow::link;
    std::unique_lock<std::mutex> hold(state.mutex);
    unsigned step = static_cast<unsigned>(index);
    if (!state.started || step > 4 || step != state.requested + 1 || state.taken != state.requested ||
        state.released != (step >= 2 ? step - 2 : 0))
        return nullptr;
    state.requested = step;
    state.changed.notify_all();
    if (!state.changed.wait_for(hold, std::chrono::seconds(20), [&] { return state.posted == step; }))
        return nullptr;
    auto obj = AHardwareBuffer_toHardwareBuffer(env, state.buffers[step - 1]);
    if (!obj || env->ExceptionCheck())
        return nullptr;
    auto roundtrip = AHardwareBuffer_fromHardwareBuffer(env, obj);
    uint64_t before = 0, after = 0;
    if (!roundtrip || AHardwareBuffer_getId(roundtrip, &after) != 0 ||
        AHardwareBuffer_getId(state.buffers[step - 1], &before) != 0 || before != after)
        return nullptr;
    state.taken = step;
    state.changed.notify_all();
    return obj;
}

extern "C" JNIEXPORT jboolean JNICALL APP(retired)(JNIEnv *, jclass, jint index) {
    auto &state = flow::link;
    std::lock_guard<std::mutex> hold(state.mutex);
    unsigned step = static_cast<unsigned>(index);
    if (step != state.released + 1 || step > 4 || state.taken < (step == 4 ? 4 : step + 1))
        return false;
    auto &buffer = state.buffers[step - 1];
    if (!buffer)
        return false;
    AHardwareBuffer_release(buffer);
    buffer = nullptr;
    state.released = step;
    state.changed.notify_all();
    return true;
}

extern "C" JNIEXPORT jboolean JNICALL APP(done)(JNIEnv *, jclass) {
    auto &state = flow::link;
    std::unique_lock<std::mutex> hold(state.mutex);
    if (state.released != 4 || state.joined || !state.worker.joinable())
        return false;
    if (!state.changed.wait_for(hold, std::chrono::seconds(15), [&] { return state.complete; }))
        return false;
    state.worker.join();
    state.joined = true;
    for (auto b : state.buffers)
        if (b)
            return false;
    return state.copied == (flow::copy ? 4u : 0u);
}

extern "C" JNIEXPORT jint JNICALL APP(bridge)(JNIEnv *, jclass) {
    std::lock_guard<std::mutex> hold(flow::link.mutex);
    return flow::link.joined ? int(flow::copy) : -1;
}
