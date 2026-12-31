// Offscreen GLES test. The same program and texture survive until stdin closes.
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { WIDTH = 96, HEIGHT = 64 };
static const GLubyte colors[4][4] = {
    {255, 0, 0, 255}, {0, 255, 0, 255}, {0, 0, 255, 255}, {255, 255, 0, 255}
};

static void check(int ok, const char *stage) {
    if (ok) return;
    fprintf(stderr, "failed=%s egl=%#x\n", stage, eglGetError());
    exit(2);
}

static GLuint shader(GLenum type, const char *source) {
    GLuint object = glCreateShader(type);
    glShaderSource(object, 1, &source, NULL);
    glCompileShader(object);
    GLint status = 0;
    glGetShaderiv(object, GL_COMPILE_STATUS, &status);
    check(status == GL_TRUE, "compile");
    return object;
}

static void draw(int number, GLint flip, int stream) {
    GLubyte pixels[HEIGHT][WIDTH][4];
    memset(pixels, 0, sizeof(pixels));
    glUniform1f(flip, (float)(number & 1));
    glClearColor(1, 0, 1, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    glReadPixels(0, 0, WIDTH, HEIGHT, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
    check(glGetError() == GL_NO_ERROR, "readback");
    unsigned differences = 0;
    for (int y = 0; y < HEIGHT; y++) {
        for (int x = 0; x < WIDTH; x++) {
            int tile = 2 * (y >= HEIGHT / 2) + ((x >= WIDTH / 2) ^ (number & 1));
            if (memcmp(pixels[y][x], colors[tile], 4) != 0) differences++;
        }
    }
    printf("frame=%d pixels=%d mismatches=%u\n", number, WIDTH * HEIGHT, differences);
    check(differences == 0, "comparison");
    if (stream) {
        check(fwrite(pixels, 1, sizeof(pixels), stdout) == sizeof(pixels), "copy");
        check(fflush(stdout) == 0, "flush");
    }
}

int main(int argc, char **argv) {
    int stream = argc == 2 && !strcmp(argv[1], "--rgba");
    check(argc == 1 || stream, "arguments");
    setvbuf(stdout, NULL, _IOLBF, 0);
    EGLDisplay d = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA, EGL_DEFAULT_DISPLAY, NULL);
    check(d != EGL_NO_DISPLAY && eglInitialize(d, NULL, NULL), "initialize");
    const EGLint attrs[] = {
        EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
        EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_ALPHA_SIZE, 8, EGL_NONE
    };
    EGLConfig config;
    EGLint n = 0;
    check(eglChooseConfig(d, attrs, &config, 1, &n) && n == 1, "config");
    const EGLint size[] = {EGL_WIDTH, WIDTH, EGL_HEIGHT, HEIGHT, EGL_NONE};
    const EGLint version[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
    EGLSurface surface = eglCreatePbufferSurface(d, config, size);
    check(surface != EGL_NO_SURFACE && eglBindAPI(EGL_OPENGL_ES_API), "pbuffer");
    EGLContext context = eglCreateContext(d, config, EGL_NO_CONTEXT, version);
    check(context != EGL_NO_CONTEXT && eglMakeCurrent(d, surface, surface, context), "context");
    printf("renderer=%s\nversion=%s\n", glGetString(GL_RENDERER), glGetString(GL_VERSION));
    GLuint vs = shader(GL_VERTEX_SHADER,
        "attribute vec2 pos; void main() { gl_Position = vec4(pos, 0., 1.); }");
    GLuint fs = shader(GL_FRAGMENT_SHADER,
        "precision mediump float; uniform sampler2D tex; uniform float flip;"
        "void main(){ vec2 uv = gl_FragCoord.xy / vec2(96.,64.);"
        "if (flip > .5) uv.x = 1. - uv.x; gl_FragColor = texture2D(tex,uv); }");
    GLuint program = glCreateProgram();
    glAttachShader(program, vs);
    glAttachShader(program, fs);
    glBindAttribLocation(program, 0, "pos");
    glLinkProgram(program);
    GLint linked = 0;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    check(linked, "link");
    glUseProgram(program);
    GLint flip = glGetUniformLocation(program, "flip");
    check(flip >= 0, "uniform");
    glUniform1i(glGetUniformLocation(program, "tex"), 0);
    GLuint texture;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA, 2, 2, 0, GL_RGBA, GL_UNSIGNED_BYTE, colors);
    const GLfloat pos[] = {-1, -1, 3, -1, -1, 3};
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, pos);
    glEnableVertexAttribArray(0);
    glDisable(GL_DITHER);
    glViewport(0, 0, WIDTH, HEIGHT);
    int number = 0;
    draw(number++, flip, stream);
    int command;
    while ((command = getchar()) != EOF) {
        check(command == 'N', "control");
        draw(number++, flip, stream);
    }
    glDeleteTextures(1, &texture);
    glDeleteProgram(program);
    glDeleteShader(vs);
    glDeleteShader(fs);
    eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroySurface(d, surface);
    eglDestroyContext(d, context);
    eglTerminate(d);
    return 0;
}
