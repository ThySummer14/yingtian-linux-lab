// Full-screen Wayland presentation in the private guest. The supervisor checks
// the final compositor output separately from these four client-side samples.
#include <SDL3/SDL.h>
#include <GLES2/gl2.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void need(int ok, const char *stage) {
    if (ok) return;
    fprintf(stderr, "failure=%s %s\n", stage, SDL_GetError());
    exit(2);
}

static void frame(SDL_Window *window, int number, int report) {
    int w, h;
    need(SDL_GetWindowSizeInPixels(window, &w, &h) && w > 4 && h > 4, "size");
    const GLubyte colors[4][3] = {{255,0,0}, {0,255,0}, {0,0,255}, {255,255,0}};
    glEnable(GL_SCISSOR_TEST);
    for (int i = 0; i < 4; i++) {
        int x = (i % 2) * (w / 2);
        int y = (i / 2) * (h / 2);
        const GLubyte *rgb = colors[i ^ (number % 2)];
        glScissor(x, y, (w + 1) / 2, (h + 1) / 2);
        glClearColor(rgb[0] / 255.f, rgb[1] / 255.f, rgb[2] / 255.f, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        GLubyte pixel[4] = {0};
        glReadPixels(x + w / 4, y + h / 4, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, pixel);
        need(!memcmp(pixel, rgb, 3), "readback");
    }
    glDisable(GL_SCISSOR_TEST);
    need(SDL_GL_SwapWindow(window), "swap");
    if (report) printf("swap=%d\n", number);
}

// Relay exactly the 96x64 pixels produced by the separate Venus client.
// This path does not reuse the expected colors to synthesize an image.
static int copy_frame(void) {
    unsigned char data[64][96][4];
    need(fread(data, 1, sizeof(data), stdin) == sizeof(data), "pixels");
    SDL_Window *window = SDL_CreateWindow("Lab readback", 640, 480, SDL_WINDOW_FULLSCREEN);
    need(window != NULL, "window");
    SDL_SyncWindow(window);
    SDL_Surface *source = SDL_CreateSurfaceFrom(96, 64, SDL_PIXELFORMAT_RGBA32, data, 96 * 4);
    need(source && SDL_FlipSurface(source, SDL_FLIP_VERTICAL), "input");
    printf("source=rgba\n");
    struct pollfd input = {.fd = STDIN_FILENO, .events = POLLIN};
    int report = 1;
    do {
        SDL_PumpEvents();
        SDL_Surface *screen = SDL_GetWindowSurface(window);
        need(screen && SDL_BlitSurfaceScaled(source, NULL, screen, NULL, SDL_SCALEMODE_NEAREST)
                    && SDL_UpdateWindowSurface(window), "copy");
        if (report) puts("copy");
        report = 0;
    } while (poll(&input, 1, 120) == 0);
    SDL_DestroySurface(source);
    SDL_DestroyWindow(window);
    SDL_Quit();
    return 0;
}

int main(int argc, char **argv) {
    if (getuid() == 0 || access("/lab/guest/present.c", R_OK) != 0) return 90;
    setvbuf(stdout, NULL, _IOLBF, 0);
    need(SDL_Init(SDL_INIT_VIDEO), "video");
    need(!strcmp(SDL_GetCurrentVideoDriver(), "wayland"), "wayland");
    if (argc == 2 && !strcmp(argv[1], "--copy")) return copy_frame();
    need(argc == 1, "arguments");
    need(SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, SDL_GL_CONTEXT_PROFILE_ES) &&
         SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 2) &&
         SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 0), "attributes");
    SDL_Window *window = SDL_CreateWindow("Lab color test", 640, 480, SDL_WINDOW_OPENGL | SDL_WINDOW_FULLSCREEN);
    need(window != NULL, "window");
    SDL_GLContext ctx = SDL_GL_CreateContext(window);
    need(ctx != NULL, "context");
    SDL_SyncWindow(window);
    printf("renderer=%s\n", glGetString(GL_RENDERER));
    printf("version=%s\n", glGetString(GL_VERSION));
    int index = 0;
    frame(window, index, 1);
    struct pollfd input = {.fd = STDIN_FILENO, .events = POLLIN};
    for (;;) {
        SDL_Event event;
        while (SDL_PollEvent(&event)) {
            if (event.type == SDL_EVENT_FINGER_DOWN) puts("down");
            if (event.type == SDL_EVENT_FINGER_UP) puts("up");
        }
        int ready = poll(&input, 1, 120);
        if (ready < 0) return 3;
        if (ready) {
            char command;
            if (read(STDIN_FILENO, &command, 1) == 0) break;
            need(command == 'N', "command");
            frame(window, ++index, 1);
        } else {
            frame(window, index, 0);
        }
    }
    SDL_GL_DestroyContext(ctx);
    SDL_DestroyWindow(window);
    SDL_Quit();
    return 0;
}
