// SPDX-License-Identifier: GPL-3.0-or-later
// Included after the pinned receiver and the source checks in display.cpp.
#include <android/sync.h>
#include <array>
#include <set>
namespace split {
namespace {
std::array<Frame, 4> frames{};
std::set<uint64_t> registered;
unsigned received, replayed, acquired, forwarded, retired, priorReads, pauses, resumed, stale;
uint32_t lastSequence;
bool complete;

void showing(bool visible) {
    DisplayPacket p{kDisplayShowing, unsigned(visible), 1, kDisplayVersion,
                    visible ? 0u : unsigned(kDisplayShowingHidden)};
    CHECK(send(wire, &p, sizeof p, MSG_NOSIGNAL) == sizeof p);
}

bool correct(const Frame &frame, unsigned step) {
    auto bytes = flow::probe(frame.buffer);
    return matches(bytes.data(), step, true, flow::width, flow::height);
}

Note note(Kind kind, unsigned step, const Frame &frame) {
    return {kind, step, frame.seq, frame.id};
}

Frame read_frame() {
    ready(wire, 25000);
    auto f = app::receive(wire);
    CHECK(f.buffer && f.width == flow::width && f.height == flow::height);
    CHECK(f.id == id(f.buffer) && f.seq > lastSequence && (f.flags & kDisplayReleaseFences));
    lastSequence = f.seq;
    registered.insert(f.id);
    CHECK(unsigned(app::registrations) == registered.size());
    if (f.fence >= 0) {
        ready(f.fence, 5000);
        auto info = sync_file_info(f.fence);
        CHECK(info && info->status == 1);
        sync_file_info_free(info);
        CHECK(close(f.fence) == 0);
        f.fence = -1;
        ++acquired;
    }
    ++received;
    return f;
}
} // namespace

// Forward the same release fence while our local copy is still owned by
// awaitRelease. Its original sync_file is checked independently afterwards.
void forward_fence(uint32_t step, int fd) {
    CHECK(step == forwarded + 1 && step <= 4 && fd >= 0);
    const auto &f = frames[step - 1];
    CHECK(f.buffer && f.id == id(f.buffer));
    CHECK(!app::send_released(wire, f.seq, fd));
    confirm(note(Release, step, f));
    ++forwarded;
}
} // namespace split

#define APP(name) Java_lab_yingtian_ipc_Check_##name
extern "C" JNIEXPORT jobject JNICALL APP(take)(JNIEnv *env, jclass, jint index) {
    using namespace split;
    unsigned step = unsigned(index);
    CHECK(step >= 1 && step <= 4 && !frames[step - 1].seq && retired == (step < 2 ? 0 : step - 2));
    if (step == 1) showing(true);
    send_note({Next, step, 0, 0});
    for (unsigned i = 0; i < 12; ++i) {
        auto f = read_frame();
        if (step > 1) CHECK(f.id != frames[step - 2].id);
        if (!correct(f, step)) {
            CHECK(step > 1 && correct(f, step - 1));
            CHECK(!app::send_released(wire, f.seq, -1));
            confirm(note(Replay, step, f));
            ++replayed;
            continue;
        }
        if (step > 1) {
            const auto &prior = frames[step - 2];
            CHECK(prior.buffer && id(prior.buffer) == prior.id && correct(prior, step - 1));
            ++priorReads;
        }
        // Hold an independent local reference in addition to the receiver cache.
        AHardwareBuffer_acquire(f.buffer);
        frames[step - 1] = f;
        auto obj = AHardwareBuffer_toHardwareBuffer(env, f.buffer);
        CHECK(obj && !env->ExceptionCheck());
        auto back = AHardwareBuffer_fromHardwareBuffer(env, obj);
        CHECK(!env->ExceptionCheck() && id(back) == f.id);
        confirm(note(Seen, step, f));
        return obj;
    }
    CHECK(false);
    return nullptr;
}

extern "C" JNIEXPORT jboolean JNICALL APP(visibility)(JNIEnv *, jclass, jboolean visible) {
    using namespace split;
    const auto &current = frames[1];
    CHECK(retired == 1 && forwarded == 1 && current.buffer && !frames[2].buffer);
    showing(visible);
    if (!visible) {
        CHECK(!pauses && !resumed);
        confirm(note(Pause, 2, current));
        ++pauses;
        // Re-send a release for frame one, long after it was retired. This
        // must not release the frame still visible in the window.
        CHECK(!frames[0].buffer && !app::send_released(wire, frames[0].seq, -1));
        confirm(note(Stale, 1, frames[0]));
        ++stale;
    } else {
        CHECK(pauses == 1 && !resumed);
        confirm(note(Resume, 2, current));
        ++resumed;
    }
    return id(current.buffer) == current.id && correct(current, 2);
}

extern "C" JNIEXPORT jboolean JNICALL APP(retired)(JNIEnv *, jclass, jint index) {
    using namespace split;
    CHECK(index >= 1 && index <= 4 && unsigned(index) == retired + 1 && forwarded == retired + 1);
    auto &frame = frames[index - 1];
    CHECK(frame.buffer);
    AHardwareBuffer_release(frame.buffer);
    frame.buffer = nullptr;
    ++retired;
    return true;
}

extern "C" JNIEXPORT jboolean JNICALL APP(done)(JNIEnv *, jclass) {
    using namespace split;
    CHECK(!complete && forwarded == 4 && retired == 4 && priorReads == 3 &&
          pauses == resumed && pauses == stale && received == 4 + replayed);
    for (const auto &f : frames) CHECK(f.seq && !f.buffer);
    app::forget_buffers();
    close_pair();
    complete = true;
    return true;
}

extern "C" JNIEXPORT jstring JNICALL APP(measurements)(JNIEnv *env, jclass) {
    using namespace split;
    CHECK(complete);
    char counts[128]{};
    int n = snprintf(counts, sizeof counts, "%u,%d,%u,%u,%u,%u,%u,%u,%u", received, app::registrations,
                     replayed, acquired, forwarded, priorReads, pauses, resumed, stale);
    CHECK(n > 0 && n < int(sizeof counts));
    return env->NewStringUTF(counts);
}
