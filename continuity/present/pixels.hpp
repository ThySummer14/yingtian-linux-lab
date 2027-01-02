// Synthetic RGBA input and a GLES consumer for actual Android native buffers.
#pragma once
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <GLES2/gl2ext.h>
#include <array>
#include <sys/stat.h>

static int W = 129, H = 83, Frames = 12;
using Pixel = std::array<uint8_t, 4>;

// Optional four-frame bridge from a checked Reims BGRA8 readback.
constexpr int Pitch = 1024, MetalW = 163, MetalH = 99, MetalBytes = MetalH * Pitch;
static std::vector<uint8_t> bgra;

static void load_metal() {
    int fd = open("frames.bgra", O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    struct stat st{};
    CHECK(fd >= 0 && fstat(fd, &st) == 0 && S_ISREG(st.st_mode) && st.st_size == 4 * MetalBytes);
    bgra.resize(4 * MetalBytes);
    size_t offset = 0;
    while (offset < bgra.size()) {
        ssize_t n = read(fd, bgra.data() + offset, bgra.size() - offset);
        CHECK(n > 0);
        offset += n;
    }
    CHECK(close(fd) == 0);
    for (int i = 0; i < 4 * MetalH; ++i) {
        auto *row = bgra.data() + i * Pitch;
        for (int x = 0; x < MetalW * 4; x += 4)
            CHECK(row[x] <= row[x+3] && row[x+1] <= row[x+3] && row[x+2] <= row[x+3]);
        for (int j = MetalW * 4; j < Pitch; ++j) CHECK(row[j] == 0x5a);
    }
    for (int i = 1; i < 4; ++i) for (int j = 0; j < i; ++j) {
        bool same = memcmp(bgra.data() + i * MetalBytes, bgra.data() + j * MetalBytes, MetalBytes) == 0;
        CHECK(same == (i == 1 && j == 0));
    }
    W = MetalW;
    H = MetalH;
    Frames = 4;
}

static Pixel expected(int n, int x, int y) {
    if (!bgra.empty()) {
        auto *p = bgra.data() + n * MetalBytes + y * Pitch + x * 4;
        return {p[2], p[1], p[0], p[3]};
    }
    if (x < 17 && y < 13) return {uint8_t(n + 27), 18, 57, 255};
    constexpr uint8_t alpha[] = {0, 1, 63, 128, 254, 255};
    const uint8_t a = alpha[(x + y * 3) % 6];
    return {uint8_t((5*x + y) % (a + 1)), uint8_t((x + 7*y) % (a + 1)),
            uint8_t((11*x + 9*y) % (a + 1)), a};
}

enum Fault { Clean, Red, Alpha, Stale };

static void paint(void *bits, int stride, int n, Fault fault) {
    CHECK(bits && stride >= W);
    auto *dst = static_cast<uint8_t *>(bits);
    for (int y = 0; y < H; ++y) {
        for (int x = 0; x < W; ++x) {
            if (!bgra.empty()) {
                // The producer converts little-endian BGRA words independently of the reference.
                uint32_t v;
                memcpy(&v, bgra.data() + n * MetalBytes + y * Pitch + x * 4, 4);
                v = (v & 0xff00ff00u) | ((v & 0xff) << 16) | ((v >> 16) & 0xff);
                if (fault == Red && n == 2 && x == 12 && y == 7) v ^= 1;
                memcpy(dst + 4 * (y * stride + x), &v, 4);
                continue;
            }
            Pixel p = expected(n == 5 && fault == Stale ? n - 1 : n, x, y);
            if (n == 5 && x == 12 && y == 7) {
                if (fault == Red) p[0] ^= 1;
                if (fault == Alpha) p[3] ^= 1;
            }
            memcpy(dst + 4 * (y * stride + x), p.data(), 4);
        }
    }
}

struct Consumer {
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    EGLSurface surface;
    EGLContext context;
    GLuint program, output, fbo;
    PFNEGLGETNATIVECLIENTBUFFERANDROIDPROC native;
    PFNEGLCREATEIMAGEKHRPROC create;
    PFNEGLDESTROYIMAGEKHRPROC destroy;
    PFNGLEGLIMAGETARGETTEXTURE2DOESPROC attach;
    unsigned checks = 0, red = 0, alpha = 0, other = 0, guard = 0, composite = 0;

    void shader(GLenum type, const char *src) {
        GLuint id = glCreateShader(type);
        glShaderSource(id, 1, &src, nullptr);
        glCompileShader(id);
        GLint ok;
        glGetShaderiv(id, GL_COMPILE_STATUS, &ok);
        CHECK(ok);
        glAttachShader(program, id);
        glDeleteShader(id);
    }

    Consumer() {
        CHECK(display != EGL_NO_DISPLAY && eglInitialize(display, nullptr, nullptr));
        EGLConfig config;
        EGLint count;
        const EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE,
                                EGL_OPENGL_ES3_BIT_KHR, EGL_NONE};
        CHECK(eglChooseConfig(display, attrs, &config, 1, &count) && count == 1);
        const EGLint size[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
        const EGLint version[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
        surface = eglCreatePbufferSurface(display, config, size);
        context = eglCreateContext(display, config, EGL_NO_CONTEXT, version);
        CHECK(surface != EGL_NO_SURFACE && context != EGL_NO_CONTEXT);
        CHECK(eglMakeCurrent(display, surface, surface, context));
        native = reinterpret_cast<decltype(native)>(eglGetProcAddress("eglGetNativeClientBufferANDROID"));
        create = reinterpret_cast<decltype(create)>(eglGetProcAddress("eglCreateImageKHR"));
        destroy = reinterpret_cast<decltype(destroy)>(eglGetProcAddress("eglDestroyImageKHR"));
        attach = reinterpret_cast<decltype(attach)>(eglGetProcAddress("glEGLImageTargetTexture2DOES"));
        CHECK(native && create && destroy && attach);
        program = glCreateProgram();
        shader(GL_VERTEX_SHADER, R"(#version 300 es
            void main() {
                vec2 p = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
                gl_Position = vec4(p, 0.0, 1.0);
            })");
        shader(GL_FRAGMENT_SHADER, R"(#version 300 es
            precision highp float;
            precision highp int;
            uniform highp sampler2D src;
            uniform int turn;
            out vec4 color;
            void main() {
                ivec2 q = ivec2(gl_FragCoord.xy);
                ivec2 last = textureSize(src, 0) - 1;
                if (turn == 1) q = ivec2(q.y, last.y - q.x);
                if (turn == 2) q = last - q;
                if (turn == 3) q = ivec2(last.x - q.y, q.x);
                color = texelFetch(src, q, 0);
            })");
        glLinkProgram(program);
        GLint ok;
        glGetProgramiv(program, GL_LINK_STATUS, &ok);
        CHECK(ok);
        glUseProgram(program);
        glDisable(GL_DITHER);
        glGenFramebuffers(1, &fbo);
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        glGenTextures(1, &output);
        glBindTexture(GL_TEXTURE_2D, output);
        glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, W, W);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, output, 0);
        CHECK(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
        CHECK(glGetError() == GL_NO_ERROR);
    }

    void sample(AHardwareBuffer *buffer, int n) {
        const EGLint attrs[] = {EGL_IMAGE_PRESERVED_KHR, EGL_TRUE, EGL_NONE};
        auto image = create(display, EGL_NO_CONTEXT, EGL_NATIVE_BUFFER_ANDROID, native(buffer), attrs);
        CHECK(image != EGL_NO_IMAGE_KHR);
        GLuint texture;
        glGenTextures(1, &texture);
        glBindTexture(GL_TEXTURE_2D, texture);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        attach(GL_TEXTURE_2D, image);
        CHECK(glGetError() == GL_NO_ERROR);
        int turn = n % 4, w = turn % 2 ? H : W, h = turn % 2 ? W : H;
        glUniform1i(glGetUniformLocation(program, "turn"), turn);
        glViewport(0, 0, w, h);
        glDisable(GL_BLEND);
        draw_and_check(n, turn, w, h, false);
        // The premultiplied foreground over white has an exact 8-bit reference.
        glClearColor(1, 1, 1, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        glEnable(GL_BLEND);
        glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        draw_and_check(n, turn, w, h, true);
        glDeleteTextures(1, &texture);
        CHECK(destroy(display, image));
        ++checks;
    }

    void draw_and_check(int n, int turn, int w, int h, bool blend) {
        glDrawArrays(GL_TRIANGLES, 0, 3);
        const int pitch = w + 2;
        std::vector<uint8_t> raw(pitch * h * 4, 0x9d);
        glPixelStorei(GL_PACK_ALIGNMENT, 1);
        glPixelStorei(GL_PACK_ROW_LENGTH, pitch);
        glReadPixels(0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, raw.data());
        CHECK(glGetError() == GL_NO_ERROR);
        // Compare in source order using the forward transform, unlike the GLSL inverse.
        for (int y = 0; y < H; ++y) for (int x = 0; x < W; ++x) {
            int u = x, v = y;
            if (turn == 1) { u = H - y - 1; v = x; }
            if (turn == 2) { u = W - x - 1; v = H - y - 1; }
            if (turn == 3) { u = y; v = W - x - 1; }
            auto *p = raw.data() + 4 * (v * pitch + u);
            Pixel ref = expected(n, x, y);
            if (blend) {
                for (int i = 0; i < 3; ++i) composite += p[i] != ref[i] + 255 - ref[3];
                composite += p[3] != 255;
                continue;
            }
            red += p[0] != ref[0];
            alpha += p[3] != ref[3];
            other += (p[1] != ref[1]) + (p[2] != ref[2]);
        }
        for (int row = 0; row < h; ++row)
            for (int j = w * 4; j < pitch * 4; ++j) guard += raw[row * pitch * 4 + j] != 0x9d;
    }

    ~Consumer() {
        glDeleteTextures(1, &output);
        glDeleteFramebuffers(1, &fbo);
        glDeleteProgram(program);
        CHECK(eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT));
        CHECK(eglDestroySurface(display, surface) && eglDestroyContext(display, context));
        CHECK(eglTerminate(display));
        CHECK(eglReleaseThread());
    }
};
