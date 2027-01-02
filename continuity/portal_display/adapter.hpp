// Restricted to the unlinked, process-local files created by check.cpp.
#pragma once
#include "receiver.hpp"
#include <set>
#include <sys/ioctl.h>

struct Profile {
    uint32_t width, height, pitch, epoch;
    bool trusted = true, linear = true, opaque = true, sdr = true;
    uint64_t minimum() const {
        uint64_t page = (uint64_t(pitch) * height + 4095) & ~uint64_t(4095);
        uint64_t rows = uint64_t(pitch) * ((uint64_t(height) + 3) & ~uint64_t(3));
        return std::max(page, rows);
    }
};

bool opaque_pixels(int fd, const Profile &p) {
    std::vector<unsigned char> row(p.width * 4);
    for (uint32_t y = 0; y < p.height; y++) {
        if (pread(fd, row.data(), row.size(), off_t(y) * p.pitch) != ssize_t(row.size())) return false;
        for (unsigned x = 3; x < row.size(); x += 4)
            if (row[x] != 255) return false;
    }
    return true;
}

struct Bridge {
    enum State { fresh, idle, selected, waiting, closed };
    State state = fresh;
    Profile profile{};
    Receiver target;
    std::unique_ptr<void, decltype(&std::free)> app{nullptr, &std::free};
    int pending = -1;
    Fd signal;
    struct stat expected{};
    unsigned forwarded = 0, returned = 0;

    bool stop() {
        state = closed;
        app.reset();
        signal.set();
        target.buffers.clear();
        target.selected.reset();
        for (auto &f : target.channels)
            f.set();
        target.wake.set();
        target.done.set();
        target.data.set();
        return false;
    }

    bool bind(const Profile &p, int n, const buf_info *described, const int *files) {
        if (state != fresh || !p.trusted || !p.linear || !p.opaque || !p.sdr || !p.epoch || !p.width ||
            !p.height || p.width > 2048 || p.height > 2048 || p.pitch > 8192 || p.pitch % 4 ||
            p.pitch < p.width * 4 || n < 1 || n > MAX_BUFS)
            return stop();
        profile = p;
        Fd send, receive, owned[MAX_BUFS];
        pair(send, receive);
        buf_info actual[MAX_BUFS]{};
        BufferInfo translated[MAX_BUFS]{};
        int copies[MAX_BUFS];
        app.reset(milin_manifest(send.fd, receive.fd, n, described, files, actual, copies));
        for (int i = 0; i < n; i++)
            owned[i].set(copies[i]);
        std::set<std::pair<dev_t, ino_t>> unique;
        for (int i = 0; i < n; i++) {
            const auto &s = actual[i];
            if (s.width != p.width || s.height != p.height || s.stride != p.pitch || s.offset || s.modifier ||
                !anlandProtocolFormatSupportsMode(s.format, false) ||
                anlandProtocolFormatToDrm(s.format) != DRM_FORMAT_ABGR8888)
                return stop();
            translated[i] = {s.stride, s.width, s.height, s.format, s.modifier, s.offset};
            // A round trip with zero extension must reproduce *all* 100 bytes.
            buf_info back{};
            memcpy(&back, &translated[i], sizeof(BufferInfo));
            if (memcmp(&back, &s, sizeof s) != 0) return stop();
            struct stat st{};
            if (fstat(copies[i], &st) || !S_ISREG(st.st_mode) || st.st_nlink ||
                st.st_size != off_t(p.minimum()) || !unique.emplace(st.st_dev, st.st_ino).second ||
                !opaque_pixels(copies[i], p))
                return stop();
        }
        // Never publish a prefix if a later slot is incompatible.
        Header h{DATA_MSG_BUFS_READY, uint32_t(n * sizeof(BufferInfo))};
        if (send_fds(target.data.fd, &h, sizeof h, copies, n) ||
            send_all(target.data.fd, translated, h.bytes))
            return stop();
        ++forwarded;
        if (!target.attach() || target.buffers.size() != size_t(n)) return stop();
        for (int i = 0; i < n; i++) {
            const auto &b = *target.buffers[i];
            const auto &a = b.attrs;
            struct stat src{}, dst{};
            if (!b.opaque || !a.success || a.format != DRM_FORMAT_XBGR8888 || a.offsets[0] || a.modifier ||
                a.strides[0] != p.pitch || b.size.x != p.width || b.size.y != p.height ||
                fstat(files[i], &src) || fstat(a.fds[0], &dst) || src.st_dev != dst.st_dev ||
                src.st_ino != dst.st_ino)
                return stop();
        }
        state = idle;
        return true;
    }

    // Neither completion protocol carries a frame id. Only one slot can be outstanding.
    bool quiet() const {
        pollfd f{target.done.fd, POLLIN, 0};
        return poll(&f, 1, 0) == 0;
    }
    bool select(int slot, uint32_t epoch, bool fallback = false) {
        expected = {};
        if (state != idle || epoch != profile.epoch || !quiet() ||
            (target.marker >= 0 && fstat(target.marker, &expected)) ||
            !milin_select(app.get(), target.wake.fd, &target.word, slot, fallback))
            return stop();
        pending = slot;
        state = selected;
        return true;
    }

    bool collect() {
        if (state != selected || target.word != unsigned(pending)) return stop();
        uint8_t status = 255;
        iovec part{&status, 1};
        alignas(cmsghdr) char control[CMSG_SPACE(MAX_BUFS * sizeof(int))]{};
        msghdr msg{};
        msg.msg_iov = &part;
        msg.msg_iovlen = 1;
        msg.msg_control = control;
        msg.msg_controllen = sizeof control;
        auto got = recvmsg(target.done.fd, &msg, MSG_DONTWAIT);
        if (got != 1) return stop();
        unsigned count = 0;
        for (auto *h = CMSG_FIRSTHDR(&msg); h; h = CMSG_NXTHDR(&msg, h)) {
            if (h->cmsg_level != SOL_SOCKET || h->cmsg_type != SCM_RIGHTS) continue;
            for (size_t i = 0; i < (h->cmsg_len - CMSG_LEN(0)) / sizeof(int); i++) {
                int fd;
                memcpy(&fd, CMSG_DATA(h) + i * sizeof(int), sizeof fd);
                signal.set(fd); // closes any earlier copy, including on rejection
                ++count;
            }
        }
        struct stat st{};
        if (status != 0 || count != 1 || !quiet() || (msg.msg_flags & MSG_CTRUNC) || fstat(signal.fd, &st) ||
            !S_ISFIFO(st.st_mode) || !st.st_ino || st.st_dev != expected.st_dev ||
            st.st_ino != expected.st_ino)
            return stop();
        // Host-only witness. A bare wire peer cannot establish which draw completed.
        if (!target.drawn || target.buffers[pending]->last != returned + 1) return stop();
        state = waiting;
        return true;
    }

    bool finish(uint32_t epoch) {
        if (state != waiting || epoch != profile.epoch || target.word != unsigned(pending) || !quiet())
            return stop();
        pollfd f{signal.fd, POLLIN, 0};
        int rc = poll(&f, 1, 0);
        if (rc == 0) return false; // still owned by the producer
        int available = 0;
        struct stat st{};
        int slotFD = target.buffers[pending]->fd.fd;
        if (rc < 0 || f.revents != POLLIN || ioctl(signal.fd, FIONREAD, &available) || available != 1 ||
            fstat(slotFD, &st) || st.st_size != off_t(profile.minimum()) || !opaque_pixels(slotFD, profile))
            return stop();
        Fd from, to, returnedSignal;
        pair(from, to);
        int pipeEnd = signal.fd;
        signal.fd = -1; // ownership goes to trigger_refresh()
        returnedSignal.set(milin_finish(app.get(), from.fd, to.fd, pipeEnd));
        char byte;
        if (read(returnedSignal.fd, &byte, 1) != 1)
            return stop(); // only readiness matters, not the byte value
        ++returned;
        pending = -1;
        state = idle;
        return true;
    }
};
