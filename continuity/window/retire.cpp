// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the API 36 transaction entry point used by iDroid. No private APIs.
#define FLOW_UNIT 5
#include "flow.hpp"
#include "pattern.hpp"
#include <android/hardware_buffer_jni.h>
#include <android/surface_control_jni.h>
#include <android/sync.h>
#include <array>
#include <chrono>
#include <condition_variable>
#include <dlfcn.h>
#include <mutex>
#include <poll.h>

namespace {
using Setter = void (*)(ASurfaceTransaction *, ASurfaceControl *, AHardwareBuffer *, int, void *,
                        ASurfaceTransaction_OnBufferRelease);
struct Ticket {
    std::mutex mutex;
    std::condition_variable signaled;
    int fence = -1;
    bool submitted = false, received = false, consumed = false;
};

// One run per instrumentation process. A callback may outlive a detached layer.
// No returned pointer references an Activity, stack, or any reusable slot.
std::array<Ticket, 4> tickets;

void released(void *ptr, int fd) {
    FLOW_REQUIRE(ptr && fd >= -1);
    auto &slot = *static_cast<Ticket *>(ptr);
    std::lock_guard<std::mutex> lock(slot.mutex);
    FLOW_REQUIRE(slot.submitted && !slot.received);
    slot.received = true;
    if (slot.consumed) {
        if (fd >= 0)
            FLOW_REQUIRE(close(fd) == 0);
        return;
    }
    slot.fence = fd;
    slot.signaled.notify_one();
}
} // namespace

#define APP(name) Java_lab_yingtian_window_Check_##name

extern "C" JNIEXPORT void JNICALL APP(enqueue)(JNIEnv *env, jclass, jobject t, jobject layer, jobject b,
                                               jint step) {
    auto set = reinterpret_cast<Setter>(dlsym(RTLD_DEFAULT, "ASurfaceTransaction_setBufferWithRelease"));
    FLOW_REQUIRE(set && step >= 0 && step <= 4 && (step != 0) == (b != nullptr));
    auto tx = ASurfaceTransaction_fromJava(env, t);
    auto control = ASurfaceControl_fromJava(env, layer);
    FLOW_REQUIRE(tx && control && !env->ExceptionCheck());
    if (step) {
        auto buffer = AHardwareBuffer_fromHardwareBuffer(env, b);
        FLOW_REQUIRE(buffer && !env->ExceptionCheck());
        auto &slot = tickets[step - 1];
        {
            std::lock_guard<std::mutex> lock(slot.mutex);
            FLOW_REQUIRE(!slot.submitted);
            slot.submitted = true;
        }
        set(tx, control, buffer, -1, &slot, released);
    } else {
        // A clear has no new frame of its own to release.
        set(tx, control, nullptr, -1, nullptr, released);
    }
    ASurfaceControl_release(control);
}

// 0 means no callback within the observation period. 1 is a signaled sync
// file, 2 a callback with no fence. Any malformed or timed-out fence fails.
extern "C" JNIEXPORT jint JNICALL APP(awaitRelease)(JNIEnv *, jclass, jint step) {
    FLOW_REQUIRE(step > 0 && step <= 4);
    auto &slot = tickets[step - 1];
    std::unique_lock<std::mutex> lock(slot.mutex);
    FLOW_REQUIRE(slot.submitted && !slot.consumed);
    bool ready = slot.signaled.wait_for(lock, std::chrono::seconds(5), [&] { return slot.received; });
    slot.consumed = true;
    int fd = slot.fence;
    slot.fence = -1;
    lock.unlock();
    if (!ready)
        return 0;
    if (fd == -1)
        return 2;
    pollfd fence{fd, POLLIN, 0};
    FLOW_REQUIRE(poll(&fence, 1, 4000) == 1 && fence.revents == POLLIN);
    struct sync_file_info *info = sync_file_info(fd);
    FLOW_REQUIRE(info != nullptr && info->status == 1);
    sync_file_info_free(info);
    FLOW_REQUIRE(close(fd) == 0);
    return 1;
}

// One never-reused CPU-written control. It is not a Reims frame. This lets
// us observe a missing callback without abandoning an active producer.
extern "C" JNIEXPORT jobject JNICALL APP(controlFrame)(JNIEnv *env, jclass) {
    AHardwareBuffer_Desc desc{};
    desc.width = 320;
    desc.height = 192;
    desc.layers = 1;
    desc.format = AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM;
    desc.usage = AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN | AHARDWAREBUFFER_USAGE_COMPOSER_OVERLAY |
                 AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE;
    AHardwareBuffer *buffer = nullptr;
    FLOW_REQUIRE(AHardwareBuffer_allocate(&desc, &buffer) == 0 && buffer);
    AHardwareBuffer_describe(buffer, &desc);
    void *data = nullptr;
    FLOW_REQUIRE(desc.stride >= desc.width);
    FLOW_REQUIRE(AHardwareBuffer_lock(buffer, AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN, -1, nullptr, &data) ==
                 0);
    for (unsigned y = 0; y < desc.height; ++y)
        for (unsigned x = 0; x < desc.width; ++x) {
            uint32_t argb = composition_test::step_color(1, x, y);
            static_cast<uint32_t *>(data)[y * desc.stride + x] =
                (argb & 0xff00ff00u) | ((argb & 255u) << 16) | ((argb >> 16) & 255u);
        }
    FLOW_REQUIRE(AHardwareBuffer_unlock(buffer, nullptr) == 0);
    jobject out = AHardwareBuffer_toHardwareBuffer(env, buffer);
    AHardwareBuffer_release(buffer);
    return out;
}

extern "C" JNIEXPORT jboolean JNICALL APP(outstanding)(JNIEnv *, jclass, jint step) {
    FLOW_REQUIRE(step > 0 && step <= 4);
    auto &slot = tickets[step - 1];
    std::lock_guard<std::mutex> lock(slot.mutex);
    return slot.submitted && !slot.received && !slot.consumed;
}
