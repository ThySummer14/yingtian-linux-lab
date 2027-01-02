// SPDX-License-Identifier: GPL-3.0-or-later
// A sampled-only source is never used as a render target. No CPU data feeds the window.
#define FLOW_UNIT 2
#include "flow.hpp"
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <GLES2/gl2ext.h>
#include <vector>

namespace flow {
namespace {
constexpr auto vertex = R"(#version 300 es
void main() {
    vec2 v = vec2(gl_VertexID == 1 ? 3.0 : -1.0, gl_VertexID == 2 ? 3.0 : -1.0);
    gl_Position = vec4(v, 0.0, 1.0);
})";
constexpr auto fragment = R"(#version 300 es
precision highp float;
uniform highp sampler2D image;
out highp vec4 pixel;
void main() {
    pixel = texelFetch(image, ivec2(gl_FragCoord.xy), 0);
})";

GLuint shader(GLenum kind, const char *code) {
    GLuint s = glCreateShader(kind);
    glShaderSource(s, 1, &code, nullptr);
    glCompileShader(s);
    GLint ok = 0;
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    FLOW_REQUIRE(ok);
    return s;
}

struct Renderer {
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    EGLContext context = EGL_NO_CONTEXT;
    EGLSurface surface = EGL_NO_SURFACE;
    GLuint program = 0;

    Renderer() {
        EGLint options[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT_KHR,
                            EGL_NONE};
        EGLConfig config{};
        EGLint count = 0;
        FLOW_REQUIRE(display != EGL_NO_DISPLAY && eglInitialize(display, nullptr, nullptr));
        FLOW_REQUIRE(eglChooseConfig(display, options, &config, 1, &count) && count == 1);
        EGLint size[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
        EGLint version[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
        surface = eglCreatePbufferSurface(display, config, size);
        context = eglCreateContext(display, config, EGL_NO_CONTEXT, version);
        FLOW_REQUIRE(context != EGL_NO_CONTEXT && surface != EGL_NO_SURFACE);
        FLOW_REQUIRE(eglMakeCurrent(display, surface, surface, context));
        program = glCreateProgram();
        for (GLuint stage : {shader(GL_VERTEX_SHADER, vertex), shader(GL_FRAGMENT_SHADER, fragment)}) {
            glAttachShader(program, stage);
            glDeleteShader(stage);
        }
        glLinkProgram(program);
        GLint linked = 0;
        glGetProgramiv(program, GL_LINK_STATUS, &linked);
        FLOW_REQUIRE(linked == GL_TRUE);
        glUseProgram(program);
        GLint slot = glGetUniformLocation(program, "image");
        FLOW_REQUIRE(slot >= 0);
        glUniform1i(slot, 0);
        glDisable(GL_DITHER);
        glDisable(GL_BLEND);
        glViewport(0, 0, width, height);
        FLOW_REQUIRE(glGetError() == GL_NO_ERROR);
    }

    ~Renderer() {
        glUseProgram(0);
        glDeleteProgram(program);
        eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        eglDestroyContext(display, context);
        eglDestroySurface(display, surface);
        eglTerminate(display);
        eglReleaseThread();
    }

    // dst == nullptr selects a throwaway verification target only.
    void draw(AHardwareBuffer *src, AHardwareBuffer *dst, uint32_t *readback) {
        FLOW_REQUIRE((dst == nullptr) != (readback == nullptr) && eglGetCurrentContext() == context);
        AHardwareBuffer_Desc desc{};
        AHardwareBuffer_describe(src, &desc);
        FLOW_REQUIRE(desc.width == width && desc.height == height && desc.layers == 1);
        FLOW_REQUIRE(desc.usage & AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE);
        FLOW_REQUIRE(!(desc.usage & AHARDWAREBUFFER_USAGE_PROTECTED_CONTENT));
        auto native = reinterpret_cast<PFNEGLGETNATIVECLIENTBUFFERANDROIDPROC>(
            eglGetProcAddress("eglGetNativeClientBufferANDROID"));
        auto create = reinterpret_cast<PFNEGLCREATEIMAGEKHRPROC>(eglGetProcAddress("eglCreateImageKHR"));
        auto destroy = reinterpret_cast<PFNEGLDESTROYIMAGEKHRPROC>(eglGetProcAddress("eglDestroyImageKHR"));
        auto attach = reinterpret_cast<PFNGLEGLIMAGETARGETTEXTURE2DOESPROC>(
            eglGetProcAddress("glEGLImageTargetTexture2DOES"));
        FLOW_REQUIRE(native && create && destroy && attach);
        GLuint textures[2], framebuffer;
        glGenTextures(2, textures);
        auto bind = [&](GLuint name, AHardwareBuffer *buffer) {
            glBindTexture(GL_TEXTURE_2D, name);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
            if (!buffer) {
                glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, width, height);
                return;
            }
            EGLint attrs[] = {EGL_IMAGE_PRESERVED_KHR, EGL_TRUE, EGL_NONE};
            EGLImageKHR img =
                create(display, EGL_NO_CONTEXT, EGL_NATIVE_BUFFER_ANDROID, native(buffer), attrs);
            FLOW_REQUIRE(img != EGL_NO_IMAGE_KHR);
            attach(GL_TEXTURE_2D, img);
            FLOW_REQUIRE(glGetError() == GL_NO_ERROR && destroy(display, img));
        };
        bind(textures[1], dst);
        glGenFramebuffers(1, &framebuffer);
        glBindFramebuffer(GL_FRAMEBUFFER, framebuffer);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, textures[1], 0);
        FLOW_REQUIRE(glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE);
        bind(textures[0], src);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        if (readback)
            glReadPixels(0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, readback);
        else
            glFinish(); // The app submits the copy without a separate acquire fence.
        FLOW_REQUIRE(glGetError() == GL_NO_ERROR);
        glDeleteFramebuffers(1, &framebuffer);
        glDeleteTextures(2, textures);
    }
};
thread_local Renderer renderer;
} // namespace

std::vector<uint32_t> probe(AHardwareBuffer *source) {
    std::vector<uint32_t> pixels(width * height);
    renderer.draw(source, nullptr, pixels.data());
    return pixels;
}

AHardwareBuffer *transfer(AHardwareBuffer *source) {
    AHardwareBuffer_Desc desc{};
    desc.width = width;
    desc.height = height;
    desc.layers = 1;
    desc.format = AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM;
    desc.usage = AHARDWAREBUFFER_USAGE_GPU_COLOR_OUTPUT | AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE |
                 AHARDWAREBUFFER_USAGE_COMPOSER_OVERLAY;
    AHardwareBuffer *target = nullptr;
    FLOW_REQUIRE(AHardwareBuffer_isSupported(&desc));
    FLOW_REQUIRE(AHardwareBuffer_allocate(&desc, &target) == 0 && target);
    renderer.draw(source, target, nullptr);
    return target;
}
} // namespace flow
