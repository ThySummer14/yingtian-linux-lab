// Signal recorders only. No compositor, timer queue, pointer capture or desktop connection.
#pragma once
#include <algorithm>
#include <array>
#include <bit>
#include <cassert>
#include <cerrno>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <optional>
#include <set>
#include <vector>
#include <sys/socket.h>
#include <unistd.h>
#ifdef NDEBUG
#error This probe needs active assertions
#endif
#if defined(__APPLE__) && !defined(MSG_CMSG_CLOEXEC)
#define MSG_CMSG_CLOEXEC 0
#endif
#include "wire.inc"

struct Vector2D {
    double x, y;
    Vector2D operator/(Vector2D other) const { return {x / other.x, y / other.y}; }
};
template <class T> struct Events {
    std::vector<T> seen;
    void emit(T value) { seen.push_back(value); }
};
struct Frames {
    int count = 0;
    void emit() { ++count; }
};
struct ITouch {
    struct SDownEvent {
        unsigned time;
        int id;
        Vector2D pos;
    };
    using SMotionEvent = SDownEvent;
    struct SUpEvent {
        unsigned time;
        int id;
    };
    using SCancelEvent = SUpEvent;
    struct {
        Events<SDownEvent> down, move;
        Events<SUpEvent> up, cancel;
        Frames frame;
    } events;
};
struct IPointer {
    struct SWarpEvent {
        unsigned time;
        Vector2D pos, unused;
    };
    struct SButtonEvent {
        unsigned time, key;
        bool down;
    };
    struct {
        Events<SWarpEvent> warp;
        Events<SButtonEvent> button;
        Frames frame;
    } events;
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
        Events<SButtonEvent> button;
        Events<STipEvent> tip;
        Events<SProximityEvent> proximity;
    } events;
};
struct Pen {
    ITablet *tablet;
    bool near = false, down = false, eraserActive = false, armed = false;
    uint32_t buttons = 0;
    Vector2D pos{}, tilt{};
    double distance = 0;
    struct Point {
        uint32_t time;
        Vector2D pos, tilt;
        double pressure, distance;
    };
    std::vector<Point> points;
    int active() { return eraserActive ? 2 : 1; }
    void arm(bool enable) { armed = enable; }
    void axis(uint32_t time, double pressure) { points.push_back({time, pos, tilt, pressure, distance}); }
#include "pen.inc"
};

using Packet = std::array<uint8_t, 28>;
static_assert(sizeof(Packet) == sizeof(Input));
struct Recorder {
    ITablet pad;
    ITouch fingers, *touch = &fingers;
    IPointer mouse, *pointer = &mouse;
    Pen stylus{&pad};
    Vector2D size;
    uint32_t displayTransform;
    Fd sender, channels[3];
    std::set<int> contacts, keys, buttons;
    std::optional<uint32_t> eventTime;
    std::optional<int> decoTouchId, clientDragTouchId;
    bool touchFramePending = false, pointerCaptured = false;
    struct {
        bool isFloatingWindowDecoration(Vector2D) { return false; }
        bool isDragging() { return false; }
        void setCursorHidden(bool) {}
        void endDrag() {}
    } touchDrag;
    void followScale() {}
    uint32_t nowMs() { return 0; } // Unstamped touches have no sample timestamp in the Milin packet.
    Recorder() {
        int fds[2];
        assert(socketpair(AF_UNIX, SOCK_STREAM, 0, fds) == 0);
        channels[2].set(fds[0]);
        sender.set(fds[1]);
    }
#include "size.inc"
    // The original input loop through its touch and tablet cases only.
// clang-format off
#include "decode.inc"
                default: return false;
            }
        }
        return false;
    }
// clang-format on
    void release(uint32_t time) {
#include "detach.inc"
        touchFramePending=false;
        eventTime.reset();
    }
    bool post(const Packet &packet) {
        return write(sender.fd,packet.data(),packet.size())==ssize_t(packet.size()) && inputs();
    }
};
