// Only the endpoints below are mocks. The included Aquamarine snippets are digest-pinned.
#pragma once
#include <algorithm>
#include <array>
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <fcntl.h>
#include <functional>
#include <memory>
#include <poll.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>
#ifdef NDEBUG
#error Keep the host checks active
#endif
#if defined(__APPLE__) && !defined(MSG_CMSG_CLOEXEC)
#define MSG_CMSG_CLOEXEC 0
#endif
#include "protocol.h"
#include "wire.inc"
extern "C" {
void *milin_manifest(int, int, int, const buf_info *, const int *, buf_info *, int *);
bool milin_select(void *, int, uint32_t *, int, bool);
int milin_raw_completion(void *, int);
int milin_finish(void *, int, int, int);
int send_fds(int, const void *, size_t, const int *, int);
int send_all(int, const void *, size_t);
}
static_assert(sizeof(buf_info) == 100 && sizeof(BufferInfo) == 28 && MAX_BUFS == 8);
static_assert(offsetof(buf_info, handle_num_fds) == sizeof(BufferInfo));

void pair(Fd &a, Fd &b, bool pipeOnly = false) {
    int fd[2];
    assert((pipeOnly ? pipe(fd) : socketpair(AF_UNIX, SOCK_STREAM, 0, fd)) == 0);
    a.set(fd[0]);
    b.set(fd[1]);
}
struct Vector2D {
    double x, y;
};
// Distinct local labels only. These values never go to a driver.
enum : unsigned {
    DRM_FORMAT_INVALID,
    DRM_FORMAT_ABGR8888,
    DRM_FORMAT_XBGR8888,
    DRM_FORMAT_ARGB8888,
    DRM_FORMAT_ABGR2101010
};
#include "format.inc"
struct Buffer {
    Fd fd;
    Vector2D size;
    bool opaque = false;
    uint64_t last = 0;
    struct {
        Vector2D size;
        bool success;
        unsigned format, offsets[1], strides[1];
        uint64_t modifier;
        int fds[1];
    } attrs{};
#include "buffer.inc"
};
using std::make_shared;
struct IOutput {
    enum { AQ_OUTPUT_PRESENT_VSYNC = 1 };
    struct SPresentEvent {
        bool presented;
        timespec *when;
        unsigned seq;
        int refresh;
        unsigned flags;
    };
    bool needsFrame = true;
    struct {
        struct {
            std::function<void()> emit;
        } frame;
        struct {
            void emit(SPresentEvent) {}
        } present;
    } events;
};

struct Receiver {
    Fd channels[3], wake, done, data;
    uint32_t word = UINT32_MAX, *index = &word;
    bool drawn = false;
    unsigned refresh = 60000, frame = 0;
    std::shared_ptr<Buffer> selected;
    std::vector<std::shared_ptr<Buffer>> buffers;
    IOutput display, *output = &display;
    int marker = -1;
    int gpuFence() { return marker < 0 ? -1 : dup(marker); } // a pipe, never a real GPU sync object
    Receiver() {
        pair(channels[0], wake, true);
        pair(channels[1], done);
        pair(channels[2], data);
    }
    bool attach() {
        Header h{};
#define makeShared make_shared
#include "attach.inc"
#undef makeShared
        return true;
    }
#include "render.inc"
};
