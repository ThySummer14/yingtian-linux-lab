// Isolated Android experiment. The producer and the final GLES consumer are synthetic.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include "display_out.hpp"

#define CHECK(c) do { if (!(c)) { fprintf(stderr, "present failure %s:%d\n", __FILE__, __LINE__); \
                                 std::exit(3); } } while (0)
#include "pixels.hpp"

struct Frame {
    AHardwareBuffer *buffer;
    uint32_t width, height, seq;
    int fence;
};

namespace app {
#include "receiver.inc"
}

struct Lab {
    static void quiet(const char *, ...) {}
    DisplayOut host{quiet};
    int sockets[2]{};
    RvgAndroidAhbSink sink{};
    AHardwareBuffer *ring[2]{};
    unsigned callbacks = 0, direct_acks = 0, released = 0, retained = 0, switches = 0;
    int stride = 0;
    bool direct, alternate;

    explicit Lab(bool ahb, bool mix) : direct(ahb || mix), alternate(mix) {
        CHECK(socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, sockets) == 0);
        host.width_ = W;
        host.height_ = H;
        host.link_ = sockets[0];
        host.reader_ = host.make_reader(&host.window_);
        CHECK(host.reader_ && host.window());
        control({kDisplayShowing, 1, 0, kDisplayVersion, 0});
        CHECK(host.showing());
        if (direct) {
            sink = host.ahb_sink();
            CHECK(sink.present && sink.retire_ring);
            AHardwareBuffer_Desc desc{};
            desc.width = W;
            desc.height = H;
            desc.layers = 1;
            desc.format = AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM;
            // Our tiny producer paints on the CPU, unlike the guest's Vulkan producer.
            desc.usage = sink.usage | AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN;
            for (auto &slot : ring) CHECK(AHardwareBuffer_allocate(&desc, &slot) == 0 && slot);
        }
    }

    void control(const DisplayPacket &msg) {
        CHECK(send(sockets[1], &msg, sizeof msg, MSG_NOSIGNAL) == ssize_t(sizeof msg));
        host.one_control(sockets[0]);
    }

    static void release(void *ctx, int fence, bool abandoned) {
        CHECK(!abandoned && fence == -1);
        ++static_cast<Lab *>(ctx)->callbacks;
    }

    bool via_ahb(int n) const { return direct && (!alternate || n % 4 < 2); }

    Frame submit(int n, Fault fault) {
        const int previous_stride = stride;
        if (via_ahb(n)) {
            AHardwareBuffer *slot = ring[n % 2];
            AHardwareBuffer_Desc desc{};
            AHardwareBuffer_describe(slot, &desc);
            void *bits = nullptr;
            CHECK(AHardwareBuffer_lock(slot, AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN, -1, nullptr, &bits) == 0);
            stride = desc.stride;
            paint(bits, stride, n, fault);
            CHECK(AHardwareBuffer_unlock(slot, nullptr) == 0);
            sink.present(sink.ctx, ring, slot, -1, DisplayOut::mono_ns(), release, this);
        } else {
            ANativeWindow_Buffer window{};
            CHECK(ANativeWindow_lock(host.window(), &window, nullptr) == 0);
            CHECK(window.width == W && window.height == H && window.format == WINDOW_FORMAT_RGBA_8888);
            stride = window.stride;
            paint(window.bits, stride, n, fault);
            CHECK(ANativeWindow_unlockAndPost(host.window()) == 0);
        }
        CHECK(!previous_stride || stride == previous_stride);
        Frame frame = app::receive(sockets[1]);
        CHECK(frame.buffer && frame.width == unsigned(W) && frame.height == unsigned(H)
              && frame.seq == unsigned(n + 1));
        if (frame.fence >= 0) {
            pollfd fd{frame.fence, POLLIN, 0};
            CHECK(poll(&fd, 1, 2000) == 1 && (fd.revents & POLLIN));
            CHECK(close(frame.fence) == 0);
            frame.fence = -1;
        }
        std::lock_guard<std::mutex> hold(host.lock_);
        CHECK(host.last_route_ == (via_ahb(n) ? DisplayOut::Route::kAhb : DisplayOut::Route::kReader));
        if (n && via_ahb(n) != via_ahb(n - 1)) ++switches;
        CHECK(host.held_.size() + host.held_ahb_.size() == (n ? 2u : 1u));
        return frame;
    }

    void acknowledge(uint32_t seq) {
        control({kDisplayReleased, seq, 0, 0, 0});
        ++released;
        if (via_ahb(seq - 1)) ++direct_acks;
        CHECK(callbacks == direct_acks);
        std::lock_guard<std::mutex> hold(host.lock_);
        CHECK(!host.held_.count(seq) && !host.held_ahb_.count(seq));
    }

    void visibility_cycle() {
        // Both the previous and the new image are still owned by the receiver.
        control({kDisplayShowing, 0, 0, kDisplayVersion, kDisplayShowingHidden});
        bool hidden = false;
        CHECK(!host.wait_until_showing(std::chrono::milliseconds(0), &hidden) && hidden);
        control({kDisplayReleased, released, 0, 0, 0});  // Duplicate of an old release.
        {
            std::lock_guard<std::mutex> hold(host.lock_);
            retained = host.held_.size() + host.held_ahb_.size();
            CHECK(retained == 2 && callbacks == direct_acks);
        }
        control({kDisplayShowing, 1, 0, kDisplayVersion, 0});
        CHECK(host.showing());
    }

    void finish() {
        CHECK(released == unsigned(Frames) && callbacks == direct_acks);
        {
            std::lock_guard<std::mutex> hold(host.lock_);
            CHECK(host.held_.empty() && host.held_ahb_.empty());
            CHECK(host.sent_.size() == size_t(app::registrations));
        }
        if (direct) {
            sink.retire_ring(sink.ctx, ring);
            for (auto *b : ring) AHardwareBuffer_release(b);
        }
        app::forget_buffers();
        for (const auto &b : app::g_buffers) CHECK(!b.buffer);
        AImageReader_delete(host.reader_);
        DisplayOut::release_buffers(host.take_fallback_buffers_locked(nullptr));
        for (int fd : sockets) CHECK(close(fd) == 0);
    }
};

int main(int argc, char **argv) {
    CHECK(argc == 3 && getuid() == 2000);
    const bool direct = !strcmp(argv[1], "ahb");
    const bool alternate = !strcmp(argv[1], "mixed");
    CHECK(direct || alternate || !strcmp(argv[1], "reader"));
    Fault fault = Clean;
    if (!strcmp(argv[2], "alpha")) fault = Alpha;
    else if (!strcmp(argv[2], "red")) fault = Red;
    else if (!strcmp(argv[2], "stale")) fault = Stale;
    else if (!strcmp(argv[2], "metal") || !strcmp(argv[2], "metal-red")) {
        load_metal();
        if (!strcmp(argv[2], "metal-red")) fault = Red;
    }
    else CHECK(!strcmp(argv[2], "clean"));
    Consumer gpu;
    Lab lab(direct, alternate);
    Frame prev{};
    for (int n = 0; n < Frames; ++n) {
        Frame current = lab.submit(n, fault);
        if (n == Frames / 2) lab.visibility_cycle();
        gpu.sample(current.buffer, n);
        if (prev.buffer) {
            CHECK(current.buffer != prev.buffer);
            gpu.sample(prev.buffer, n - 1);
            lab.acknowledge(prev.seq);
        }
        prev = current;
    }
    lab.acknowledge(prev.seq);
    lab.finish();
    printf("present %s %s %ld %u %u %u %u %u %u %d %d %u %u %u %u\n",
           argv[1], argv[2], sysconf(_SC_PAGESIZE), gpu.checks, gpu.red, gpu.alpha, gpu.other, gpu.guard,
           gpu.composite, lab.stride, app::registrations, lab.released, lab.callbacks, lab.retained,
           lab.switches);
    return gpu.red || gpu.alpha || gpu.other || gpu.guard || gpu.composite ? 2 : 0;
}
