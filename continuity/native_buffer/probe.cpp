// Fixed Android NDK target comparison. Every EGLClientBuffer comes from a real, live AHardwareBuffer.
#include <android/hardware_buffer.h>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <sys/socket.h>
#include <unistd.h>
#include <vector>

#define CHECK(c) do { if (!(c)) { std::fprintf(stderr, "native buffer check %d\n", __LINE__); \
                                 std::exit(3); } } while (0)
#include "../present/pixels.hpp"

static_assert(EGL_ANDROID_image_native_buffer == 1);
static_assert(EGL_NATIVE_BUFFER_ANDROID == 0x3140);

struct Handles {
    AHardwareBuffer *source = nullptr, *received = nullptr;
    unsigned stride = 0, releases = 0, closed = 0;

    void drop(AHardwareBuffer *&b) {
        CHECK(b);
        AHardwareBuffer_release(b);
        b = nullptr;
        ++releases;
    }

    AHardwareBuffer *produce(bool transfer, int n, Fault fault) {
        AHardwareBuffer_Desc desc{};
        desc.width = W;
        desc.height = H;
        desc.layers = 1;
        desc.format = AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM;
        desc.usage = AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE | AHARDWAREBUFFER_USAGE_GPU_COLOR_OUTPUT |
                     AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN;
        CHECK(!AHardwareBuffer_allocate(&desc, &source) && source);
        AHardwareBuffer_describe(source, &desc);
        stride = desc.stride;
        void *bits = nullptr;
        CHECK(!AHardwareBuffer_lock(source, AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN, -1, nullptr, &bits));
        paint(bits, stride, n, fault);
        CHECK(!AHardwareBuffer_unlock(source, nullptr));
        if (!transfer) return source;

        int pair[2];
        CHECK(!socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, pair));
        CHECK(!AHardwareBuffer_sendHandleToUnixSocket(source, pair[0]));
        CHECK(!AHardwareBuffer_recvHandleFromUnixSocket(pair[1], &received) && received);
        drop(source);
        for (int fd : pair) {
            CHECK(!close(fd));
            ++closed;
        }
        AHardwareBuffer_Desc after{};
        AHardwareBuffer_describe(received, &after);
        CHECK(after.width == desc.width && after.height == desc.height && after.stride == stride &&
              after.format == desc.format && after.layers == desc.layers && after.usage == desc.usage);
        return received;
    }
};

// Reuse the existing shader, FBO, guard bytes and comparison on the exact EGLImage under test.
static void sample(Consumer &gpu, EGLImageKHR image, int n) {
    GLuint texture = 0;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    gpu.attach(GL_TEXTURE_2D, image);
    CHECK(texture && glGetError() == GL_NO_ERROR);
    const int turn = n % 4, w = turn % 2 ? H : W, h = turn % 2 ? W : H;
    glUniform1i(glGetUniformLocation(gpu.program, "turn"), turn);
    glViewport(0, 0, w, h);
    glDisable(GL_BLEND);
    gpu.draw_and_check(n, turn, w, h, false);
    glClearColor(1, 1, 1, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    gpu.draw_and_check(n, turn, w, h, true);
    glDeleteTextures(1, &texture);
    CHECK(glGetError() == GL_NO_ERROR);
}

static bool contains(const char *extensions, const char *name) {
    if (!extensions) return false;
    const auto size = std::strlen(name);
    for (auto p = extensions; (p = std::strstr(p, name)); p += size) {
        if ((p == extensions || p[-1] == ' ') && (!p[size] || p[size] == ' ')) return true;
    }
    return false;
}

static void run(Consumer &gpu, int transfer, int preserve, int index) {
    const int n = index < 4 ? index : 5;
    const Fault fault = index < 4 ? Clean : static_cast<Fault>(index - 3);
    Handles handles;
    AHardwareBuffer *buffer = handles.produce(transfer, n, fault);
    CHECK(eglGetError() == EGL_SUCCESS);
    EGLClientBuffer client = gpu.native(buffer);
    CHECK(client && eglGetError() == EGL_SUCCESS);
    const EGLint attrs[] = {EGL_IMAGE_PRESERVED_KHR, EGL_TRUE, EGL_NONE};
    const EGLenum targets[] = {EGL_ANDROID_image_native_buffer, EGL_NATIVE_BUFFER_ANDROID};
    EGLint errors[2]{};
    int created[2]{}, destroyed = 0;
    gpu.red = gpu.alpha = gpu.other = gpu.guard = gpu.composite = 0;
    // Alternate order so neither result depends on always being queried first.
    for (int step = 0; step < 2; ++step) {
        int i = step ^ (index & 1);
        CHECK(eglGetError() == EGL_SUCCESS);
        EGLImageKHR image = gpu.create(gpu.display, EGL_NO_CONTEXT, targets[i], client,
                                       preserve ? attrs : nullptr);
        errors[i] = eglGetError();
        if (image == EGL_NO_IMAGE_KHR) continue;
        created[i] = 1;
        if (i == 1) sample(gpu, image, n);
        CHECK(gpu.destroy(gpu.display, image) && eglGetError() == EGL_SUCCESS);
        ++destroyed;
    }
    handles.drop(transfer ? handles.received : handles.source);
    CHECK(!handles.source && !handles.received);
    std::printf("%d %d %d %u %d %d %d %d %d %u %u %u %u %u %u %u\n",
                transfer, preserve, index, handles.stride, created[0], errors[0], created[1], errors[1],
                destroyed, handles.releases, handles.closed, gpu.red, gpu.alpha, gpu.other, gpu.guard, gpu.composite);
}

int main() {
    std::setvbuf(stdout, nullptr, _IONBF, 0);
    {
        Consumer gpu;
        auto ext = eglQueryString(gpu.display, EGL_EXTENSIONS);
        auto gl = reinterpret_cast<const char *>(glGetString(GL_EXTENSIONS));
        CHECK(ext && gl && glGetError() == GL_NO_ERROR && eglGetError() == EGL_SUCCESS);
        std::printf("native-buffer %ld %d %d %d %d %d %d\n", sysconf(_SC_PAGESIZE),
                    EGL_ANDROID_image_native_buffer, EGL_NATIVE_BUFFER_ANDROID,
                    contains(ext, "EGL_ANDROID_image_native_buffer"),
                    contains(ext, "EGL_ANDROID_get_native_client_buffer"),
                    contains(ext, "EGL_KHR_image_base"), contains(gl, "GL_OES_EGL_image"));
        for (int transfer : {0, 1})
            for (int preserve : {0, 1})
                for (int index = 0; index < 7; ++index) run(gpu, transfer, preserve, index);
    }
    std::puts("released");
}
