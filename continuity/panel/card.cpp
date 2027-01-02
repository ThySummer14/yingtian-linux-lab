// SPDX-License-Identifier: GPL-3.0-or-later
// Only synthetic pixels. The AHB attached to the GLES framebuffer goes directly to SurfaceControl.
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <GLES2/gl2ext.h>
#include <android/hardware_buffer.h>
#include <android/hardware_buffer_jni.h>
#include <jni.h>
#include <vector>
#include "../reims/pattern.hpp"

namespace {
constexpr int W = 163, H = 99;

struct Card {
    AHardwareBuffer *ahb = nullptr;
    EGLDisplay d = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    EGLSurface surface = EGL_NO_SURFACE;
    EGLContext context = EGL_NO_CONTEXT;
    EGLImageKHR image = EGL_NO_IMAGE_KHR;
    PFNEGLDESTROYIMAGEKHRPROC destroyImage = nullptr;
    GLuint texture = 0, fbo = 0, program = 0;

    ~Card() {
        if (context && eglGetCurrentContext() == context) {
            glDeleteProgram(program);
            glDeleteFramebuffers(1, &fbo);
            glDeleteTextures(1, &texture);
            eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        }
        if (image) destroyImage(d, image);
        if (surface) eglDestroySurface(d, surface);
        if (context) eglDestroyContext(d, context);
        // The default EGLDisplay is shared with the app's UI process.
        eglReleaseThread();
        if (ahb) AHardwareBuffer_release(ahb);
    }

    bool attach() {
        AHardwareBuffer_Desc desc{};
        desc.width = W;
        desc.height = H;
        desc.layers = 1;
        desc.format = AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM;
        desc.usage = AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE | AHARDWAREBUFFER_USAGE_GPU_COLOR_OUTPUT |
                     AHARDWAREBUFFER_USAGE_COMPOSER_OVERLAY;
        if (AHardwareBuffer_allocate(&desc, &ahb)) return false;
        if (!d || !eglInitialize(d, nullptr, nullptr)) return false;
        const EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE,
                                EGL_OPENGL_ES3_BIT_KHR, EGL_NONE};
        EGLConfig config;
        EGLint count;
        if (!eglChooseConfig(d, attrs, &config, 1, &count) || count != 1) return false;
        const EGLint size[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
        const EGLint ver[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
        surface = eglCreatePbufferSurface(d, config, size);
        context = eglCreateContext(d, config, EGL_NO_CONTEXT, ver);
        if (!surface || !context || !eglMakeCurrent(d, surface, surface, context)) return false;
        auto native = reinterpret_cast<PFNEGLGETNATIVECLIENTBUFFERANDROIDPROC>(
            eglGetProcAddress("eglGetNativeClientBufferANDROID"));
        auto create = reinterpret_cast<PFNEGLCREATEIMAGEKHRPROC>(eglGetProcAddress("eglCreateImageKHR"));
        destroyImage = reinterpret_cast<PFNEGLDESTROYIMAGEKHRPROC>(eglGetProcAddress("eglDestroyImageKHR"));
        auto bind = reinterpret_cast<PFNGLEGLIMAGETARGETTEXTURE2DOESPROC>(
            eglGetProcAddress("glEGLImageTargetTexture2DOES"));
        if (!native || !create || !destroyImage || !bind) return false;
        auto client = native(ahb);
        if (!client) return false;
        image = create(d, EGL_NO_CONTEXT, EGL_NATIVE_BUFFER_ANDROID, client, nullptr);
        if (!image) return false;
        glGenTextures(1, &texture);
        glBindTexture(GL_TEXTURE_2D, texture);
        bind(GL_TEXTURE_2D, image);
        glGenFramebuffers(1, &fbo);
        glBindFramebuffer(GL_FRAMEBUFFER, fbo);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
        return glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE &&
               glGetError() == GL_NO_ERROR;
    }

    bool shader(GLenum type, const char *source) {
        GLuint shader = glCreateShader(type);
        glShaderSource(shader, 1, &source, nullptr);
        glCompileShader(shader);
        GLint ok;
        glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
        if (ok) glAttachShader(program, shader);
        glDeleteShader(shader);
        return ok;
    }

    bool draw(int fault) {
        program = glCreateProgram();
        if (!shader(GL_VERTEX_SHADER, R"(#version 300 es
            void main() {
                gl_Position = vec4(gl_VertexID == 1 ? 3. : -1., gl_VertexID == 2 ? 3. : -1., 0., 1.);
            })")) return false;
        if (!shader(GL_FRAGMENT_SHADER, R"(#version 300 es
            precision highp float;
            precision highp int;
            uniform int fault;
            out vec4 value;
            void main() {
                ivec2 p = ivec2(gl_FragCoord.xy);
                vec2 corner = vec2(max(abs(2*p - ivec2(161,97)) - ivec2(90,42), ivec2(0)));
                float a = dot(corner, corner) <= 400. ? 128. : 0.;
                value = vec4(a,0.,0.,a) / 255.;
                if (p == ivec2(54,36) && fault == 1) value.a = 1.;
                if (p == ivec2(52,37) && fault == 2) value.r = 32./255.;
            })")) return false;
        glLinkProgram(program);
        GLint ok;
        glGetProgramiv(program, GL_LINK_STATUS, &ok);
        if (!ok) return false;
        glUseProgram(program);
        glUniform1i(glGetUniformLocation(program, "fault"), fault);
        glDisable(GL_DITHER);
        glViewport(0, 0, W, H);
        glDrawArrays(GL_TRIANGLES, 0, 3);
        glFinish();
        // Validate the source without replacing or repacking the image being submitted.
        std::vector<uint8_t> pixels(W * H * 4);
        glReadPixels(0, 0, W, H, GL_RGBA, GL_UNSIGNED_BYTE, pixels.data());
        if (glGetError() != GL_NO_ERROR) return false;
        for (int y = 0; y < H; ++y) for (int x = 0; x < W; ++x) {
            auto *p = &pixels[4 * (y * W + x)];
            const auto ref = composition_test::reference(x, y, 0, false);
            const int red = fault == 2 && x == 52 && y == 37 ? 32 : ((ref >> 16) & 255);
            const int alpha = fault == 1 && x == 54 && y == 36 ? 255 : (ref >> 24);
            if (p[0] != red || p[1] || p[2] || p[3] != alpha) return false;
        }
        return true;
    }
};
}

extern "C" JNIEXPORT jobject JNICALL Java_lab_yingtian_panel_Check_card(JNIEnv *env, jclass, jint fault) {
    if (fault < 0 || fault > 2 || eglGetCurrentContext() != EGL_NO_CONTEXT) return nullptr;
    Card c;
    if (!c.attach() || !c.draw(fault)) return nullptr;
    return AHardwareBuffer_toHardwareBuffer(env, c.ahb);
}
