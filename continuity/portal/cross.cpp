// Only anonymous socketpairs. Handles are pipe ends and are never imported by graphics APIs.
#include <cassert>
#include <cerrno>
#include <cstdio>
#include <cstdint>
#include <cstring>
#include <set>
#include <vector>
#include <sys/socket.h>
#include <unistd.h>
#ifdef NDEBUG
#error This probe requires active assertions
#endif
#if defined(__APPLE__) && !defined(MSG_CMSG_CLOEXEC)
#define MSG_CMSG_CLOEXEC 0
#endif
#include "wire.inc"

extern "C" {
void check_hello(const uint32_t *, int, const int *);
void offer_milin(int, const int *, int);
int receive_milin(int, int, bool);
int receive_done(int);
void classify_input(int, int);
int send_fds(int, const void *, size_t, const int *, int);
}

struct Stream {
    int fd[2];
    Stream() { assert(socketpair(AF_UNIX, SOCK_STREAM, 0, fd) == 0); }
    ~Stream() {
        close(fd[0]);
        close(fd[1]);
    }
};
struct Handles {
    int in[8], out[8];
    Handles() {
        for (int i = 0; i < 8; i++) {
            int p[2];
            assert(pipe(p) == 0);
            in[i] = p[0];
            out[i] = p[1];
        }
    }
    ~Handles() {
        for (int i = 0; i < 8; i++) {
            close(in[i]);
            close(out[i]);
        }
    }
};

void cross_manifest(int n, bool fromMilin, bool toMilin) {
    Stream s;
    Handles pipes;
    if (fromMilin)
        offer_milin(s.fd[0], pipes.in, n);
    else {
        Header h{200, uint32_t(sizeof(BufferInfo) * n)};
        BufferInfo info[8]{};
        for (int i = 0; i < n; i++)
            info[i] = {4800, 1200, 800, 1, 0, 0};
        assert(send_fds(s.fd[0], &h, sizeof h, pipes.in, n) == 0);
        assert(write(s.fd[0], info, h.bytes) == ssize_t(h.bytes));
    }
    bool accepted;
    if (toMilin)
        accepted = receive_milin(s.fd[1], n, fromMilin) == 1;
    else {
        Fd fds[8];
        Header h{};
        accepted = receive(s.fd[1], h, fds, 8);
        assert(accepted == !fromMilin);
        assert(h.kind == 200 && h.bytes == unsigned(n) * (fromMilin ? 100 : 28));
        for (int i = 0; i < n; i++)
            assert(fds[i].fd >= 0);
        if (!fromMilin) {
            BufferInfo info[8]{};
            assert(readAll(s.fd[1], info, h.bytes) && info[n - 1].width == 1200);
        }
    }
    // Prove a declined manifest stopped at the header. Discard that stream, including its body.
    unsigned char pending[801];
    auto left = recv(s.fd[1], pending, sizeof pending, MSG_PEEK | MSG_DONTWAIT);
    if (fromMilin != toMilin)
        assert(left == n * (fromMilin ? 100 : 28));
    else
        assert(left == -1 && (errno == EWOULDBLOCK || errno == EAGAIN));
    printf("M %d %d %d %d %d\n", n, fromMilin, toMilin, accepted, left > 0 ? int(left) : 0);
}

// Exercise the real status-byte sender. An optional pipe stands in for a render fence.
bool notify(int fd, bool drawn, int signal) {
    Fd channels[2];
    channels[1].set(dup(fd));
    auto gpuFence = [signal]() { return signal < 0 ? -1 : dup(signal); };
#include "done.inc"
    return true;
}

void completion(bool drawn, bool signal) {
    Stream s;
    Handles pipes;
    assert(notify(s.fd[0], drawn, signal ? pipes.in[0] : -1));
    unsigned char byte;
    assert(recv(s.fd[1], &byte, 1, MSG_PEEK) == 1 && byte == (drawn ? 0 : 1));
    Fd copy;
    copy.set(receive_done(s.fd[1]));
    if (signal) {
        char value;
        assert(copy.fd >= 0 && write(pipes.out[0], "F", 1) == 1 && read(copy.fd, &value, 1) == 1 &&
               value == 'F');
    } else
        assert(copy.fd == -1);
    printf("F %u %d\n", unsigned(byte), copy.fd >= 0);
}

// The signals below record output from the original Stylus methods and selected detach statements.
struct Vector2D {
    double x, y;
};
struct Panel {
    Vector2D size;
    uint32_t displayTransform;
#include "size.inc"
};
template <class Event> struct Signal {
    std::vector<Event> sent;
    void emit(Event e) { sent.push_back(e); }
};
struct ITablet {
    struct SButtonEvent {
        int tool;
        uint32_t timeMs, button;
        bool down;
    };
    struct STipEvent {
        int tool;
        uint32_t timeMs;
        Vector2D absolute;
        bool down;
    };
    struct SProximityEvent {
        int tool;
        uint32_t timeMs;
        Vector2D absolute;
        bool in;
    };
    struct {
        Signal<SButtonEvent> button;
        Signal<STipEvent> tip;
        Signal<SProximityEvent> proximity;
    } events;
};
struct ITouch {
    struct SCancelEvent {
        unsigned time;
        int id;
    };
    struct {
        Signal<SCancelEvent> cancel;
        struct {
            int count = 0;
            void emit() { ++count; }
        } frame;
    } events;
};
struct Pen {
    ITablet *tablet;
    bool near = false, down = false, eraserActive = false;
    uint32_t buttons = 0;
    Vector2D pos{};
    double lastPressure = 0;
    int active() { return eraserActive ? 2 : 1; }
    void arm(bool) {} // no timerfd or asynchronous leave on this host
    void axis(uint32_t, double pressure) { lastPressure = pressure; }
#include "pen.inc"
};

int main() {
    uint32_t ids[8];
    assert(fread(ids, sizeof ids, 1, stdin) == 1 && ids[7] == sizeof(BufferInfo));
    {
        Stream s;
        Handles pipes;
        check_hello(ids, s.fd[0], pipes.in);
        Header header{};
        Fd handles[5];
        assert(receive(s.fd[1], header, handles, 5) && header.kind == 10 && header.bytes == 0);
        for (int i = 0; i < 5; i++) {
            char sent = char('A' + i), got;
            assert(write(pipes.out[i], &sent, 1) == 1 && read(handles[i].fd, &got, 1) == 1 && sent == got);
        }
    }
    for (int n : {1, 2, 8})
        for (bool from : {false, true})
            for (bool to : {false, true})
                cross_manifest(n, from, to);
    completion(true, true);
    completion(true, false);
    completion(false, false);
    const unsigned rotations[]{0, 3, 0, 1};
    for (unsigned expected : rotations) {
        uint32_t p[3];
        assert(fread(p, sizeof p, 1, stdin) == 1 && p[2] == expected);
        Panel panel{{double(p[0]), double(p[1])}, p[2]};
        auto upright = panel.uprightSize();
        assert(upright.x == 1200 && upright.y == 800);
    }
    Input packet{};
    const unsigned types[]{
        1, 1, 6, 1, 1, 6, INPUT_AXIS_FINGER, INPUT_AXIS_STOP, INPUT_TABLET_AXES, INPUT_TABLET_TOOL};
    for (int i = 0; i < 10; i++) {
        Stream s;
        assert(fread(&packet, sizeof packet, 1, stdin) == 1 && packet.type == types[i]);
        assert(write(s.fd[0], &packet, sizeof packet) == sizeof packet);
        classify_input(s.fd[1], i);
    }
    assert(getchar() == EOF);
    ITablet tablet;
    ITouch input;
    ITouch *touch = &input;
    Pen stylus{&tablet};
    float pressure;
    memcpy(&pressure, &packet.c, sizeof pressure);
    stylus.state(10, {.25, .625}, pressure, packet.d);
    assert(stylus.down && stylus.near && stylus.buttons == TOOL_BUTTON1 && stylus.lastPressure == .75);
    std::set<int> contacts{7, 11}, keys, buttons;
    for (unsigned time : {12, 13}) {
#include "detach.inc"
    }
    assert(!stylus.down && !stylus.near && !stylus.buttons && contacts.empty());
    assert(tablet.events.tip.sent.size() == 2 && !tablet.events.tip.sent.back().down);
    assert(tablet.events.button.sent.size() == 2 && !tablet.events.button.sent.back().down);
    assert(tablet.events.proximity.sent.size() == 2 && !tablet.events.proximity.sent.back().in);
    assert(input.events.cancel.sent.size() == 2 && input.events.frame.count == 1);
    assert(input.events.cancel.sent[0].id == 7 && input.events.cancel.sent[1].id == 11);
    printf("OK %u %zu %zu\n", ids[4], input.events.cancel.sent.size(), tablet.events.tip.sent.size());
}
