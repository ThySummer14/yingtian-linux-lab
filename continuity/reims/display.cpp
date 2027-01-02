// SPDX-License-Identifier: GPL-3.0-or-later
// A temporary display host in a disposable AVD. No user windows or screenshots.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#include "display_out.hpp"
#include "pattern.hpp"
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <GLES2/gl2ext.h>

#define CHECK(p)                                                                                             \
    do {                                                                                                     \
        if (!(p)) {                                                                                          \
            fprintf(stderr, "panel failure %d\n", __LINE__);                                                 \
            _exit(4);                                                                                        \
        }                                                                                                    \
    } while (0)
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
    int socket[2]{};
    RvgWindowConfig win{};
    RvgAndroidAhbSink ahb{};
    void control(const DisplayPacket &p) {
        CHECK(send(socket[1], &p, sizeof p, MSG_NOSIGNAL) == sizeof p);
        host.one_control(socket[0]);
    }
    unsigned w = 0, h = 0, previousStep = 0;
    bool askAhb = false;
    Frame previous{};
    RvgDisplayFrame *saved = nullptr;
    uint8_t *savedPixels = nullptr;
    void start(RvgGraphicsDeviceConfig &cfg, bool direct) {
        askAhb = direct;
        w = cfg.headless_mode_width;
        h = cfg.headless_mode_height;
        CHECK((w == 320 && h == 192) || (w == 3408 && h == 2272));
        CHECK(socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, socket) == 0);
        host.width_ = w;
        host.height_ = h;
        host.link_ = socket[0];
        host.reader_ = host.make_reader(&host.window_);
        CHECK(host.reader_ && host.window());
        control({kDisplayShowing, 1, 0, kDisplayVersion, 0});
        CHECK(host.showing());
        win.struct_size = sizeof win;
        win.mode_width = w;
        win.mode_height = h;
        cfg.window = &win;
        if (direct) {
            ahb = host.ahb_sink();
            rvg_android_set_ahb_sink(&ahb);
        } else
            rvg_android_set_ahb_sink(nullptr);
        rvg_android_set_native_window(host.window());
        fprintf(stderr, "panel start %u %u %s\n", w, h, askAhb ? "ahb" : "reader");
    }
    std::vector<uint32_t> read(AHardwareBuffer *b) {
        static EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
        static EGLSurface surface;
        static EGLContext context;
        if (!context) {
            CHECK(d != EGL_NO_DISPLAY && eglInitialize(d, nullptr, nullptr));
            EGLConfig config;
            EGLint count;
            EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT_KHR,
                              EGL_NONE};
            CHECK(eglChooseConfig(d, attrs, &config, 1, &count) && count == 1);
            EGLint size[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
            EGLint version[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
            surface = eglCreatePbufferSurface(d, config, size);
            context = eglCreateContext(d, config, EGL_NO_CONTEXT, version);
            CHECK(surface != EGL_NO_SURFACE && context != EGL_NO_CONTEXT);
            CHECK(eglMakeCurrent(d, surface, surface, context));
        }
        auto native = reinterpret_cast<PFNEGLGETNATIVECLIENTBUFFERANDROIDPROC>(
            eglGetProcAddress("eglGetNativeClientBufferANDROID"));
        auto create = reinterpret_cast<PFNEGLCREATEIMAGEKHRPROC>(eglGetProcAddress("eglCreateImageKHR"));
        auto destroy = reinterpret_cast<PFNEGLDESTROYIMAGEKHRPROC>(eglGetProcAddress("eglDestroyImageKHR"));
        auto attach = reinterpret_cast<PFNGLEGLIMAGETARGETTEXTURE2DOESPROC>(
            eglGetProcAddress("glEGLImageTargetTexture2DOES"));
        CHECK(native && create && destroy && attach);
        EGLint a[] = {EGL_IMAGE_PRESERVED_KHR, EGL_TRUE, EGL_NONE};
        auto image = create(d, EGL_NO_CONTEXT, EGL_NATIVE_BUFFER_ANDROID, native(b), a);
        CHECK(image != EGL_NO_IMAGE_KHR);
        GLuint tex, fb;
        glGenTextures(1, &tex);
        glBindTexture(GL_TEXTURE_2D, tex);
        attach(GL_TEXTURE_2D, image);
        glGenFramebuffers(1, &fb);
        glBindFramebuffer(GL_FRAMEBUFFER, fb);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0);
        CHECK(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
        std::vector<uint32_t> raw(w * h);
        glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, raw.data());
        CHECK(!glGetError());
        glDeleteFramebuffers(1, &fb);
        glDeleteTextures(1, &tex);
        CHECK(destroy(d, image));
        return raw;
    }

    bool matches(const void *raw, unsigned step, bool rgba) const {
        const auto *bytes = static_cast<const uint8_t *>(raw);
        for (unsigned y = 0; y < h; ++y)
            for (unsigned x = 0; x < w; ++x) {
                unsigned want = composition_test::step_color(step, x, y);
                if (rgba) want = (want & 0xff00ff00u) | ((want & 255u) << 16) | ((want >> 16) & 255u);
                uint32_t got;
                memcpy(&got, bytes + 4 * (w * y + x), 4);
                if (got != want) return false;
            }
        return true;
    }
    void ack(Frame &frame) {
        if (!frame.buffer) return;
        control({kDisplayReleased, frame.seq, 0, 0, 0});
        std::lock_guard<std::mutex> hold(host.lock_);
        CHECK(!host.held_.count(frame.seq) && !host.held_ahb_.count(frame.seq));
        frame = {};
    }
    Frame receive() {
        pollfd q{socket[1], POLLIN, 0};
        CHECK(poll(&q, 1, 4000) == 1 && (q.revents & POLLIN));
        Frame frame = app::receive(socket[1]);
        CHECK(frame.buffer && frame.width == w && frame.height == h);
        if (frame.fence >= 0) {
            pollfd wait{frame.fence, POLLIN, 0};
            CHECK(poll(&wait, 1, 4000) == 1 && (wait.revents & POLLIN));
            CHECK(close(frame.fence) == 0);
            frame.fence = -1;
        }
        // A fallback is a different configuration even when its pixels agree.
        std::lock_guard<std::mutex> hold(host.lock_);
        CHECK(host.held_ahb_.count(frame.seq) == unsigned(askAhb));
        CHECK(host.held_.count(frame.seq) == unsigned(!askAhb));
        return frame;
    }
    void verify(RvgGraphicsDevice *dev, unsigned step) {
        CHECK(step == previousStep + 1 && step <= 4);
        // A completion can replay the still-displayed IOSurface before a new present.
        Frame frame{};
        for (unsigned i = 0; i < 12; ++i) {
            frame = receive();
            CHECK(frame.buffer != previous.buffer);
            auto v = read(frame.buffer);
            if (matches(v.data(), step, true)) break;
            CHECK(previousStep && matches(v.data(), previousStep, true));
            ack(frame);
        }
        CHECK(frame.buffer);
        if (previous.buffer) {
            auto v = read(previous.buffer);
            CHECK(matches(v.data(), previousStep, true));
            ack(previous);
        }
        previous = frame;
        uint32_t width = 0, height = 0;
        uint8_t *pixels = nullptr;
        uint64_t count = 0;
        RvgDisplayFrame *held = nullptr;
        CHECK(rvg_graphics_device_display_frame_at(dev, 0, &count, &held, &pixels, &width, &height) ==
              RVG_OK);
        CHECK(held && pixels && width == w && height == h && matches(pixels, step, false));
        if (saved) {
            CHECK(matches(savedPixels, previousStep, false));
            rvg_display_frame_release(saved);
        }
        saved = held;
        savedPixels = pixels;
        previousStep = step;
    }
    void finish() {
        CHECK(previousStep == 4);
        ack(previous);
        rvg_display_frame_release(saved);
        saved = nullptr;
        savedPixels = nullptr;
    }
    void cleanup() {
        CHECK(!previous.buffer && !saved && previousStep == 4);
        app::forget_buffers();
        AImageReader_delete(host.reader_);
        DisplayOut::release_buffers(host.take_fallback_buffers_locked(nullptr));
        for (int fd : socket)
            CHECK(close(fd) == 0);
        fprintf(stderr, "panel verified 4 3 3\n");
    }
};

// Lives until rvg_quiesce_for_exit. The remote control socket has just one synthetic client.
static Lab *lab;
void lab_begin(RvgGraphicsDeviceConfig &cfg) {
    const char *mode = getenv("LAB_NATIVE");
    if (!mode) return;
    CHECK(!strcmp(mode, "reader") || !strcmp(mode, "ahb"));
    lab = new Lab;
    lab->start(cfg, !strcmp(mode, "ahb"));
}
void lab_read(RvgGraphicsDevice *dev, unsigned step) {
    CHECK(lab);
    if (step)
        lab->verify(dev, step);
    else
        lab->finish();
}
void lab_end() {
    if (lab) lab->cleanup();
}
