// No live source exists here. Only a closed, deterministic pen trace and generated touch events.
#include "adapter.hpp"
#include <cstdio>
#include <iostream>
#include <type_traits>

extern "C" {
void collect(InputEvent *, int, int, int, int, int, const float *, int, int, int64_t);
void geometry(uint32_t *, uint32_t, uint32_t, size_t);
void tilt_reference(float *);
void scroll(Packet *, uint32_t, bool);
}
using Four = std::array<InputEvent, 4>;
constexpr Source known = Source::milin_v1;
constexpr unsigned epoch = 1;

Four nextSample() {
    int id, type, caps, device, flags, buttons;
    int64_t time;
    float data[6];
    assert(std::cin >> id >> type >> caps >> device);
    for (auto &value : data)
        assert(std::cin >> value);
    assert(std::cin >> flags >> buttons >> time);
    Four events{};
    collect(events.data(), 4, id, type, caps, device, data, flags, buttons, time);
    return events;
}
InputEvent touch(int action, int id = 0, float x = 120, float y = 60) {
    float data[]{x, y};
    InputEvent event{};
    collect(&event, 1, id, action, 0, 0, data, 0, 0, 0);
    return event;
}
void panel(Recorder &sink, unsigned turn) {
    uint32_t whr[3];
    geometry(whr, turn % 2 ? 512 : 768, turn % 2 ? 768 : 512, turn);
    sink.size = {double(whr[0]), double(whr[1])};
    sink.displayTransform = whr[2];
}
void feed(Adapter &bridge, const Four &events) {
    for (auto &e : events)
        assert(bridge.accept(known, epoch, e));
}
void fingers(Adapter &bridge, Recorder &r) {
    assert(bridge.accept(known, epoch, touch(INPUT_ACTION_DOWN, 7)));
    assert(bridge.accept(known, epoch, touch(INPUT_ACTION_DOWN, 11, 240, 160)));
    assert(r.contacts.empty() && r.fingers.events.down.seen.empty());
    assert(bridge.accept(known, epoch, touch(-1)));
    auto &output = r.fingers.events;
    assert(output.down.seen.size() == 2 && output.frame.count == 1 && r.contacts.size() == 2);
    assert(output.down.seen[0].pos.x == 120 / r.uprightSize().x &&
           output.down.seen[1].pos.y == 160 / r.uprightSize().y);
}
void stroke(unsigned turn, const std::array<Four, 12> &frames) {
    Recorder r;
    panel(r, turn);
    Adapter bridge(r, epoch, turn % 2 ? 512 : 768, turn % 2 ? 768 : 512, true);
    float tilt[2];
    tilt_reference(tilt);
    auto &pen = r.stylus;
    auto &signals = r.pad.events;
    for (unsigned index = 0; index < frames.size(); index++) {
        auto &f = frames[index];
        for (int stage = 0; stage < 3; stage++) {
            assert(bridge.accept(known, epoch, f[stage]));
            assert(pen.points.size() == index); // no axis, tip or pressure before FRAME
        }
        bool delivered = bridge.accept(known, epoch, f[3]);
        if (index == 11) {
            assert(f[3].tablet_frame.flags == TABLET_FLAG_CANCELED && !delivered);
            assert(!pen.near && !pen.down && !pen.buttons && pen.points.size() == 11);
            assert(!bridge.accept(known, epoch, f[0]));
            break;
        }
        assert(delivered && pen.points.size() == index + 1);
        const auto &point = pen.points.back();
        assert(point.time == f[3].tablet_frame.time_msec);
        assert(point.pressure == f[1].tablet_position.pressure &&
               point.distance == f[2].tablet_tilt.distance);
        if (index < 10) {
            assert(std::abs(point.tilt.x - tilt[0]) < 0.00001 && std::abs(point.tilt.y - tilt[1]) < 0.00001);
            assert(pen.down == (index >= 1 && index <= 7));
            if (pen.down) {
                assert(point.pressure == index / 8.0);
                assert(point.pos.x * 16 == std::round(point.pos.x * 16) &&
                       point.pos.y * 16 == std::round(point.pos.y * 16));
                printf("P %u %.0f %.0f %.0f %u\n", turn, point.pos.x * 16, point.pos.y * 16,
                       point.pressure * 8, pen.buttons);
            }
        } else
            assert(pen.eraserActive && pen.down && pen.buttons == TOOL_BUTTON1);
        if (index == 2) fingers(bridge, r);
        if (index == 3) {
            for (auto e : {touch(INPUT_ACTION_MOVE, 7, 128, 72), touch(INPUT_ACTION_UP, 11), touch(-1)})
                assert(bridge.accept(known, epoch, e));
            assert(r.fingers.events.move.seen.at(0).id == 7 && r.fingers.events.up.seen.at(0).id == 11);
        }
        if (index == 9) {
            assert(pen.armed && !pen.down && !pen.buttons);
            pen.leave(point.time); // explicitly trigger the synthetic timer, no latency claim
        }
    }
    assert(signals.tip.seen.size() == 4 && signals.button.seen.size() == 6 &&
           signals.proximity.seen.size() == 4);
    assert(signals.tip.seen.back().timeMs == 1120 && !signals.button.seen.back().down);
    for (size_t i = 0; i < 4; i++) {
        assert(signals.tip.seen[i].down == (i % 2 == 0) && signals.tip.seen[i].tool == int(i / 2) + 1);
        assert(signals.proximity.seen[i].in == (i % 2 == 0));
    }
    assert(r.fingers.events.cancel.seen.size() == 1 && r.fingers.events.cancel.seen[0].id == 7);
    printf("S %u %u %zu %zu %zu %d\n", turn, r.displayTransform, pen.points.size(), signals.tip.seen.size(),
           signals.button.seen.size(), r.fingers.events.frame.count);
}

// All errors are terminal for the generation, even if they arise in the middle of a stroke.
template <typename Action> void interruption(const char *name, const Four &down, Action interrupt) {
    Recorder r;
    panel(r, 0);
    Adapter bridge(r, epoch, 768, 512, true);
    feed(bridge, down);
    fingers(bridge, r);
    assert(r.stylus.near && r.stylus.down && r.stylus.buttons == TOOL_BUTTON1);
    if constexpr (std::is_invocable_v<Action, Adapter &, Recorder &>)
        assert(!interrupt(bridge, r));
    else
        assert(!interrupt(bridge));
    assert(!r.stylus.near && !r.stylus.down && !r.stylus.buttons && r.contacts.empty());
    assert(!bridge.accept(known, epoch, down[0]));
    assert(r.stylus.points.size() == 1 && r.pad.events.tip.seen.size() == 2 &&
           r.pad.events.button.seen.size() == 2);
    assert(r.fingers.events.cancel.seen.size() == 2 && r.fingers.events.frame.count == 2);
    assert(r.fingers.events.cancel.seen[0].id == 7 && r.fingers.events.cancel.seen[1].id == 11);
    printf("R %s\n", name);
}

void controls(const std::array<Four, 12> &frames) {
    auto run = [&](const char *label, auto action) { interruption(label, frames[2], action); };
    auto bad = [&](const char *label, auto change) {
        Four next = frames[3];
        change(next);
        run(label, [&](Adapter &b) {
            for (auto &e : next)
                if (!b.accept(known, epoch, e)) return false;
            return true;
        });
    };
    bad("no_pressure", [](Four &e) { e[0].tablet_tool.capabilities &= ~TABLET_CAP_PRESSURE; });
    bad("no_tilt", [](Four &e) { e[0].tablet_tool.capabilities &= ~TABLET_CAP_TILT; });
    bad("no_distance", [](Four &e) { e[0].tablet_tool.capabilities &= ~TABLET_CAP_DISTANCE; });
    bad("wrong_tool", [](Four &e) { e[2].tablet_tilt.tool_id++; });
    bad("wrong_device", [](Four &e) { e[0].tablet_tool.device_id++; });
    bad("missing_tilt", [](Four &e) { e[2] = e[3]; });
    bad("nan", [](Four &e) { e[1].tablet_position.x = NAN; });
    bad("outside", [](Four &e) { e[1].tablet_position.x = 768; });
    bad("pressure_range", [](Four &e) { e[1].tablet_position.pressure = 1.25f; });
    bad("tilt_range", [](Four &e) { e[2].tablet_tilt.tilt_x = 100; });
    bad("distance_range", [](Four &e) { e[2].tablet_tilt.distance = -1; });
    bad("unknown_button", [](Four &e) { e[3].tablet_frame.buttons = 4; });
    bad("time_reversed", [](Four &e) { e[3].tablet_frame.time_msec = 1000; });
    bad("tip_outside_proximity", [](Four &e) { e[3].tablet_frame.flags = TABLET_FLAG_TIP_DOWN; });
    bad("touch_between_axes", [](Four &e) { e[2] = touch(INPUT_ACTION_MOVE, 7); });
    run("disconnect", [](Adapter &b) { return b.stop(); });
    for (auto [limit, name] : {std::pair{1, "tool_only"}, {2, "missing_axes"}, {3, "missing_frame"}}) {
        run(name, [&](Adapter &b) {
            for (int i = 0; i < limit; i++)
                assert(b.accept(known, epoch, frames[3][i]));
            return b.stop();
        });
    }
    run("rotation", [&](Adapter &b) {
        for (int i = 0; i < 3; i++)
            assert(b.accept(known, epoch, frames[3][i]));
        return b.accept(known, epoch + 1, frames[3][3]);
    });
    run("unknown_source", [&](Adapter &b) { return b.accept(Source::unknown, epoch, frames[3][0]); });
    run("unstamped_rotation", [&](Adapter &b, Recorder &r) {
        panel(r, 1);
        return b.accept(known, epoch, frames[3][0]);
    });
    run("resize", [&](Adapter &b, Recorder &r) {
        r.size.x += 10;
        return b.accept(known, epoch, frames[3][0]);
    });
    run("second_tool", [&](Adapter &b) { return b.accept(known, epoch, frames[10][0]); });
    run("duplicate_touch", [](Adapter &b) { return b.accept(known, epoch, touch(INPUT_ACTION_DOWN, 7)); });
    run("orphan_move", [](Adapter &b) { return b.accept(known, epoch, touch(INPUT_ACTION_MOVE, 9)); });
    run("unknown_touch_action", [](Adapter &b) { return b.accept(known, epoch, touch(3, 7)); });
    run("unframed_touch", [&](Adapter &b) {
        assert(b.accept(known, epoch, touch(INPUT_ACTION_UP, 7)));
        return b.accept(known, epoch, frames[3][0]);
    });
    for (bool stop : {false, true}) {
        Packet raw{};
        scroll(&raw, 1, stop);
        InputEvent e;
        memcpy(&e, raw.data() + sizeof(Header), sizeof e);
        run(stop ? "portal_stop" : "portal_scroll",
            [&](Adapter &b) { return b.accept(Source::portal, epoch, e); });
        run(stop ? "wrong_tag_stop" : "wrong_tag_scroll",
            [&](Adapter &b) { return b.accept(known, epoch, e); });
    }
    for (bool confirmed : {false, true}) {
        Recorder r;
        panel(r, 0);
        Adapter invalid(r, epoch, confirmed ? 512 : 768, 512, confirmed);
        assert(!invalid.accept(known, epoch, frames[0][0]) && r.stylus.points.empty());
    }
    puts("NO_GEOMETRY 2");
}
int main() {
    for (unsigned turn = 0; turn < 4; turn++) {
        std::array<Four, 12> frames;
        for (auto &sample : frames)
            sample = nextSample();
        stroke(turn, frames);
        if (!turn) controls(frames);
    }
    assert((std::cin >> std::ws).eof());
}
