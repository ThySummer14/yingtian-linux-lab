// One synthetic, confirmed display generation. No raw-stream sniffing or device endpoints.
#pragma once
#include "recorder.hpp"
#include "anland_tablet.h"

extern "C" {
void pen_packets(Packet *, const float *, uint32_t, bool, bool, bool, bool, bool);
void finger(Packet *, int, int, float, float);
}
enum class Source { unknown, milin_v1, portal };

class Adapter {
    Recorder &output;
    uint32_t generation, active = 0, staging = 0, lastTime = 0;
    const uint32_t transform;
    const Vector2D buffer;
    anland_tablet tablet{};
    unsigned part = 0;
    std::vector<Packet> pending;
    std::set<int> ids;
    bool live = true;

    bool inside(float x, float y) const {
        auto bounds = output.uprightSize();
        return x >= 0 && y >= 0 && x < bounds.x && y < bounds.y;
    }
    bool touch(const InputEvent &e) {
        if (part) return stop();
        Packet encoded{};
        if (e.type == INPUT_TYPE_TOUCH_FRAME) {
            if (pending.empty()) return stop();
            finger(&encoded, -1, 0, 0, 0);
            for (const auto &record : pending)
                if (!output.post(record)) return stop();
            pending.clear();
            return output.post(encoded) || stop();
        }
        const auto &t = e.touch;
        int id = t.pointer_id;
        if (pending.size() >= 32 || id < 0 || !inside(t.x, t.y)) return stop();
        switch (t.action) {
        case INPUT_ACTION_DOWN:
            if (ids.size() >= 16 || !ids.insert(id).second) return stop();
            break;
        case INPUT_ACTION_MOVE:
            if (!ids.contains(id)) return stop();
            break;
        case INPUT_ACTION_UP:
            if (!ids.erase(id)) return stop();
            break;
        default:
            return stop();
        }
        finger(&encoded, t.action, id, t.x, t.y);
        pending.push_back(encoded);
        return true;
    }
    bool publish(const anland_tablet_sample &sample) {
        if (sample.flags & TABLET_FLAG_CANCELED) {
            lastTime = sample.time_msec;
            return stop();
        }
        bool near = sample.flags & TABLET_FLAG_PROXIMITY;
        bool tip = sample.flags & TABLET_FLAG_TIP_DOWN;
        if (!inside(sample.x, sample.y) || (!tip && sample.pressure != 0) || sample.time_msec < lastTime ||
            (!active && !near))
            return stop();
        active = near ? sample.tool_id : 0;
        lastTime = sample.time_msec;
        const float values[]{sample.x,      sample.y,      sample.pressure,
                             sample.tilt_x, sample.tilt_y, sample.distance};
        Packet events[3]{};
        pen_packets(events, values, lastTime, near, tip, sample.tool_type == TABLET_TOOL_ERASER,
                    sample.buttons & TABLET_BUTTON_PRIMARY, sample.buttons & TABLET_BUTTON_SECONDARY);
        for (const auto &event : events)
            if (!output.post(event)) return stop();
        return true;
    }

  public:
    Adapter(Recorder &out, uint32_t epoch, unsigned width, unsigned height, bool uprightConfirmed)
        : output(out), generation(epoch), transform(out.displayTransform), buffer(out.size) {
        auto expected = out.uprightSize();
        live = epoch && uprightConfirmed && transform < 4 && width && height && width == expected.x &&
               height == expected.y;
    }
    Adapter(const Adapter &) = delete;
    ~Adapter() { stop(); }
    bool stop() {
        if (!live) return false;
        live = false;
        pending.clear();
        ids.clear();
        unsigned cursor = 0;
        anland_tablet_sample before{}, released{};
        while (anland_tablet_release_next(&tablet, &cursor, &before, &released)) {
            assert(released.flags == TABLET_FLAG_CANCELED && !released.buttons && !released.pressure);
        }
        output.release(lastTime);
        return false; // Terminal. A new display requires a new, explicitly bound adapter.
    }
    bool accept(Source source, uint32_t epoch, const InputEvent &event) {
        if (!live || source != Source::milin_v1 || epoch != generation ||
            output.displayTransform != transform || output.size.x != buffer.x || output.size.y != buffer.y)
            return stop();
        if (event.type == INPUT_TYPE_TOUCH || event.type == INPUT_TYPE_TOUCH_FRAME) return touch(event);
        constexpr unsigned order[]{INPUT_TYPE_TABLET_TOOL, INPUT_TYPE_TABLET_POSITION, INPUT_TYPE_TABLET_TILT,
                                   INPUT_TYPE_TABLET_FRAME};
        if (!pending.empty() || event.type != order[part]) return stop();
        if (!part) {
            const auto &tool = event.tablet_tool;
            // The target always emits all three axes. Missing capabilities are not zeros.
            if (tool.capabilities != (TABLET_CAP_PRESSURE | TABLET_CAP_TILT | TABLET_CAP_DISTANCE) ||
                (active && tool.tool_id != active))
                return stop();
            staging = tool.tool_id;
        }
        uint32_t id;
        memcpy(&id, &event.tablet_tool.tool_id, sizeof id);
        if (id != staging) return stop();
        static_assert(sizeof(anland_device_input_t) == sizeof(InputEvent));
        anland_device_input_t typed;
        memcpy(&typed, &event, sizeof typed);
        anland_tablet_sample before{}, sample{};
        int result = anland_tablet_feed(&tablet, &typed, &before, &sample);
        if (result != (part == 3)) return stop();
        part = (part + 1) % 4;
        return part != 0 || publish(sample);
    }
};
