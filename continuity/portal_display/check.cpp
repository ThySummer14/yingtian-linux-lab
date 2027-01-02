// Self-contained fixtures. Only regular files created here and immediately unlinked may be enrolled.
#include "adapter.hpp"
#include <cstdlib>

std::set<int> open_fds() {
    std::set<int> result;
    for (int fd = 0; fd < 256; fd++)
        if (fcntl(fd, F_GETFD) >= 0) result.insert(fd);
    return result;
}
unsigned checks = 0;
struct CheckClosed {
    std::set<int> before = open_fds();
    ~CheckClosed() {
        assert(before == open_fds());
        ++checks;
    }
};
using Bytes = std::vector<uint8_t>;
struct Pool {
    Profile p;
    int count;
    Fd slots[MAX_BUFS];
    int handles[MAX_BUFS]{};
    buf_info info[MAX_BUFS]{};
    std::array<Bytes, MAX_BUFS> expected;

    Bytes pixels(int i, unsigned frame) const {
        Bytes raw(p.minimum(), 0xa5);
        for (unsigned y = 0; y < p.height; y++)
            for (unsigned x = 0; x < p.width; x++) {
                const auto at = y * p.pitch + x * 4;
                raw[at] = uint8_t(i * 31 + x);
                raw[at + 1] = uint8_t(y * 7 + frame);
                raw[at + 2] = uint8_t(x ^ y ^ frame);
                raw[at + 3] = 255;
            }
        return raw;
    }
    Pool(int n, Profile layout) : p(layout), count(n) {
        for (int i = 0; i < n; i++) {
            char path[] = "slot.XXXXXX";
            handles[i] = mkstemp(path);
            assert(handles[i] >= 0 && unlink(path) == 0);
            slots[i].set(handles[i]);
            info[i] = {p.pitch, p.width, p.height, 1, 0, 0, 0, 0, {}};
            expected[i] = pixels(i, 0);
            assert(write(handles[i], expected[i].data(), expected[i].size()) == ssize_t(expected[i].size()));
        }
    }
    void paint(Receiver &r, int index, unsigned frame) const {
        assert(r.selected && r.selected == r.buffers.at(index));
        const auto &attrs = r.selected->attrs;
        auto raw = pixels(index, frame);
        for (unsigned y = 0; y < p.height; y++) {
            auto offset = attrs.offsets[0] + y * attrs.strides[0];
            assert(pwrite(attrs.fds[0], raw.data() + y * p.pitch, p.width * 4, offset) ==
                   ssize_t(p.width * 4));
        }
        r.drawn = true;
    }
    void verify() const {
        for (int i = 0; i < count; i++) {
            Bytes got(expected[i].size());
            assert(pread(handles[i], got.data(), got.size(), 0) == ssize_t(got.size()));
            assert(got == expected[i]); // includes all other slots, pitch padding and the allocation tail
        }
    }
    bool bind(Bridge &b) const { return b.bind(p, count, info, handles); }
};

constexpr Profile landscape{61, 17, 256, 7}, portrait{17, 61, 256, 8}, sparse{1021, 5, 4096, 9};
void good(int n, Profile layout) {
    CheckClosed guard;
    Pool pool(n, layout);
    Bridge bridge;
    assert(pool.bind(bridge) && bridge.forwarded == 1);
    auto &r = bridge.target;
    for (unsigned k = 0; k < unsigned(n) * 2; k++) {
        int slot = n - 1 - int(k % n);
        Fd input, output;
        pair(input, output, true);
        r.marker = input.fd;
        r.display.events.frame.emit = [&] { pool.paint(r, slot, k + 1); };
        assert(bridge.select(slot, layout.epoch));
        assert(r.render() && r.buffers[slot]->last == k + 1);
        input.set();
        r.marker = -1; // relinquish the sender's FD before collecting the receiver's
        assert(bridge.collect());
        assert(!bridge.finish(layout.epoch) && bridge.state == Bridge::waiting && bridge.returned == k);
        assert(write(output.fd, "R", 1) == 1);
        assert(bridge.finish(layout.epoch) && bridge.returned == k + 1 && bridge.state == Bridge::idle);
        pool.expected[slot] = pool.pixels(slot, k + 1);
        pool.verify();
        printf("A %u %d %u %d\n", layout.epoch, n, k + 1, slot);
    }
    bridge.stop();
    pool.verify();
}

template <typename Change> void rejected(const char *name, Change change, Profile p = landscape) {
    CheckClosed guard;
    Pool pool(2, p);
    Bridge bridge;
    change(pool);
    assert(!pool.bind(bridge) && bridge.state == Bridge::closed && bridge.forwarded == 0);
    assert(!bridge.select(0, p.epoch));
    printf("M %s\n", name);
}

void manifests() {
    rejected("source", [](Pool &f) { f.p.trusted = false; });
    rejected("unknown_layout", [](Pool &f) { f.p.linear = false; });
    rejected("unknown_alpha", [](Pool &f) { f.p.opaque = false; });
    rejected("unknown_color", [](Pool &f) { f.p.sdr = false; });
    rejected("zero_slots", [](Pool &f) { f.count = 0; });
    rejected("excess_slots", [](Pool &f) { f.count = MAX_BUFS + 1; });
    rejected("same_backing", [](Pool &f) { f.handles[1] = f.handles[0]; });
    rejected("fd_metadata", [](Pool &f) { f.info[1].handle_num_fds = 1; });
    rejected("private_count", [](Pool &f) { f.info[1].handle_num_ints = 1; });
    rejected("private_tail", [](Pool &f) { f.info[1].handle_ints[15] = 19; });
    rejected("offset", [](Pool &f) { f.info[1].offset = 16; });
    rejected("modifier", [](Pool &f) { f.info[1].modifier = 1; });
    rejected("hdr", [](Pool &f) { f.info[1].format = 43; });
    rejected("rgbx", [](Pool &f) { f.info[1].format = 2; });
    rejected("shape", [](Pool &f) { f.info[1].height++; });
    rejected("width_range", [](Pool &f) { f.info[1].width = UINT32_MAX; });
    rejected("pitch", [](Pool &f) { f.info[1].stride = 120; });
    rejected("short", [](Pool &f) { assert(!ftruncate(f.handles[1], off_t(f.p.minimum() - 1))); });
    rejected("missing_row_padding", [](Pool &f) { assert(!ftruncate(f.handles[1], 20480)); }, sparse);
    rejected("transparent", [](Pool &f) { assert(pwrite(f.handles[1], "\0", 1, 3) == 1); });
}

using Action = std::function<bool(Bridge &, Pool &, Fd &)>;
void terminal(const char *name, Action attempt) {
    CheckClosed guard;
    Pool pool(2, landscape);
    Bridge bridge;
    assert(pool.bind(bridge));
    Fd input, output;
    pair(input, output, true);
    auto &r = bridge.target;
    r.marker = input.fd;
    r.display.events.frame.emit = [&] { pool.paint(r, 1, 1); };
    assert(!attempt(bridge, pool, output));
    assert(bridge.state == Bridge::closed && !bridge.returned && r.buffers.empty());
    assert(!bridge.select(0, landscape.epoch));
    printf("F %s\n", name);
}
void begin(Bridge &b) {
    assert(b.select(1, landscape.epoch));
}
void draw(Bridge &b) {
    begin(b);
    assert(b.target.render());
}
void wait_for_marker(Bridge &b) {
    draw(b);
    assert(b.collect());
}
void unfiltered(bool skip) {
    CheckClosed guard;
    Pool pool(2, landscape);
    Bridge bridge;
    assert(pool.bind(bridge));
    auto &r = bridge.target;
    r.display.needsFrame = !skip;
    r.display.events.frame.emit = [&] { pool.paint(r, 1, 1); };
    draw(bridge);
    unsigned char code = 255;
    assert(recv(r.done.fd, &code, 1, MSG_PEEK) == 1 && code == unsigned(skip) && r.drawn != skip);
    int result = milin_raw_completion(bridge.app.get(), r.done.fd);
    assert(result == -1 && !bridge.returned);
    if (!skip) pool.expected[1] = pool.pixels(1, 1);
    pool.verify();
    bridge.stop(); // isolated observation only, never authorize delivery
    printf("C %u %d\n", unsigned(code), result);
}
void frames() {
    terminal("slot_range", [](Bridge &b, Pool &, Fd &) { return b.select(2, 7); });
    terminal("invalid_index", [](Bridge &b, Pool &, Fd &) {
        begin(b);
        b.target.word = UINT32_MAX;
        assert(!b.target.render());
        return b.stop();
    });
    terminal("fallback", [](Bridge &b, Pool &, Fd &) { return b.select(0, 7, true); });
    terminal("stale_generation", [](Bridge &b, Pool &, Fd &) { return b.select(0, 6); });
    terminal("reselect", [](Bridge &b, Pool &, Fd &) {
        wait_for_marker(b);
        return b.select(0, 7);
    });
    terminal("skip", [](Bridge &b, Pool &, Fd &) {
        b.target.display.needsFrame = false;
        draw(b);
        return b.collect();
    });
    terminal("skip_with_fence", [](Bridge &b, Pool &, Fd &) {
        begin(b);
        assert(send_fds(b.target.channels[1].fd, "\1", 1, &b.target.marker, 1) == 0);
        return b.collect();
    });
    terminal("queued_status", [](Bridge &b, Pool &, Fd &) {
        assert(write(b.target.channels[1].fd, "\0", 1) == 1);
        return b.select(0, 7);
    });
    terminal("no_fence", [](Bridge &b, Pool &, Fd &) {
        b.target.marker = -1;
        draw(b);
        return b.collect();
    });
    terminal("late_epoch", [](Bridge &b, Pool &, Fd &) {
        wait_for_marker(b);
        return b.finish(8);
    });
    terminal("changed_slot", [](Bridge &b, Pool &, Fd &) {
        wait_for_marker(b);
        b.target.word = 0;
        return b.finish(7);
    });
    terminal("lost_signal", [](Bridge &b, Pool &, Fd &out) {
        wait_for_marker(b);
        out.set();
        return b.finish(7);
    });
    terminal("duplicate_signal", [](Bridge &b, Pool &, Fd &out) {
        wait_for_marker(b);
        assert(write(out.fd, "RR", 2) == 2);
        return b.finish(7);
    });
    terminal("disconnect", [](Bridge &b, Pool &, Fd &) {
        wait_for_marker(b);
        return b.stop();
    });
    terminal("foreign_fence", [](Bridge &b, Pool &, Fd &) {
        Fd a, c;
        pair(a, c, true);
        begin(b);
        b.target.marker = a.fd;
        assert(b.target.render());
        return b.collect();
    });
    terminal("duplicate", [](Bridge &b, Pool &, Fd &) {
        draw(b);
        assert(write(b.target.channels[1].fd, "!", 1) == 1);
        return b.collect();
    });
    terminal("unknown_status", [](Bridge &b, Pool &, Fd &) {
        begin(b);
        assert(send_fds(b.target.channels[1].fd, "?", 1, &b.target.marker, 1) == 0);
        return b.collect();
    });
    terminal("extra_fence", [](Bridge &b, Pool &, Fd &) {
        begin(b);
        int fds[]{b.target.marker, b.target.marker};
        assert(send_fds(b.target.channels[1].fd, "\0", 1, fds, 2) == 0);
        return b.collect();
    });
    terminal("no_draw", [](Bridge &b, Pool &, Fd &) {
        begin(b);
        assert(send_fds(b.target.channels[1].fd, "\0", 1, &b.target.marker, 1) == 0);
        return b.collect();
    });
    terminal("shrunk", [](Bridge &b, Pool &f, Fd &out) {
        wait_for_marker(b);
        assert(!ftruncate(f.handles[1], off_t(f.p.minimum() - 1)) && write(out.fd, "R", 1) == 1);
        return b.finish(7);
    });
    terminal("alpha_changed", [](Bridge &b, Pool &f, Fd &out) {
        wait_for_marker(b);
        assert(pwrite(f.handles[1], "\0", 1, 3) == 1 && write(out.fd, "R", 1) == 1);
        return b.finish(7);
    });
}

int main() {
    auto baseline = open_fds();
    for (auto layout : {landscape, portrait, sparse}) {
        printf("B %u %llu\n", layout.epoch, static_cast<unsigned long long>(layout.minimum()));
    }
    unfiltered(false);
    unfiltered(true);
    for (int n : {1, 2, 8}) {
        for (auto layout : {landscape, portrait, sparse}) {
            good(n, layout);
            assert(open_fds() == baseline);
        }
    }
    manifests();
    assert(open_fds() == baseline);
    frames();
    assert(open_fds() == baseline);
    printf("FD 256 %u 0\n", checks);
}
