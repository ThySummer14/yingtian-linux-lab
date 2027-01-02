// SPDX-License-Identifier: GPL-3.0-or-later
// A synthetic launcher and sequential clients. Run only in a new, isolated Android VM.
#include <android/sharedmem.h>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <initializer_list>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
#include "gsi_gpu.h"
#include "reims_graphics_wire.h"
#include "RgfxUserClientABI.hpp"

static void check(bool ok, const char *stage) {
    if (!ok) {
        fprintf(stderr, "reims-test: %s\n", stage);
        _exit(2);
    }
}

static int handoff(int fd) {
    auto child = fcntl(fd, F_DUPFD_CLOEXEC, 32);
    check(child >= 0, "fd copy");
    return child;
}

static size_t hello(int fd, int &region) {
    gsi_gpu_msg msg{};
    iovec iov{&msg, sizeof(msg)};
    alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))]{};
    msghdr m{};
    m.msg_iov = &iov;
    m.msg_iovlen = 1;
    m.msg_control = control;
    m.msg_controllen = sizeof control;
    check(recvmsg(fd, &m, 0) == sizeof msg && !(m.msg_flags & (MSG_CTRUNC | MSG_TRUNC)), "hello size");
    check(msg.magic == GSI_GPU_MAGIC && msg.op == GSI_GPU_HELLO && msg.a[2] == GSI_GPU_KIND_REIMS &&
              msg.a[1] == RGFX_VERSION,
          "not a Reims HELLO");
    auto *c = CMSG_FIRSTHDR(&m);
    check(c && c->cmsg_level == SOL_SOCKET && c->cmsg_type == SCM_RIGHTS &&
              c->cmsg_len == CMSG_LEN(sizeof(int)),
          "region descriptor");
    memcpy(&region, CMSG_DATA(c), sizeof region);
    struct stat st{};
    check(fstat(region, &st) == 0 && st.st_size > 0 && static_cast<uint64_t>(st.st_size) == msg.a[0] &&
              msg.a[0] <= GSI_GPU_REGION_MAX && msg.a[0] >= RGFX_DEVICE_INFO_OFFSET + sizeof(RgfxDeviceInfo),
          "region bounds");
    RgfxDeviceInfo info{};
    check(pread(region, &info, sizeof info, RGFX_DEVICE_INFO_OFFSET) == sizeof info &&
              info.version == RGFX_DEVICE_INFO_VERSION,
          "region device info");
    printf("hello %llu %u %u\n", (unsigned long long)msg.a[0], RGFX_VERSION, info.version);
    return msg.a[0];
}

struct Client {
    int fd;
    size_t size;
    uint64_t id;
    int regionFd;
    uint8_t *block = nullptr;
    uint64_t blockOffset = 0;
    uint64_t blockSize = 64u << 20;
    void *slot = nullptr;
    size_t reserved = 0;
    uint64_t expectedAddress = 0;
    void region(const gsi_gpu_msg &q, gsi_gpu_msg &a) {
        // A separate local view of the block in this synthetic process. No
        // user-controlled address is used as a system call's mapping target.
        if (q.selector == GSI_GPU_UP_MAP) {
            check(q.nscalars == 4 && !block && slot && q.a[2] == blockSize && size >= blockSize &&
                      q.a[1] <= size - blockSize && q.a[0] == expectedAddress + q.a[1] &&
                      q.a[3] == GSI_GPU_MAP_WRITE,
                  "map block");
            blockOffset = q.a[1];
            block = static_cast<uint8_t *>(
                mmap(nullptr, blockSize, PROT_READ | PROT_WRITE, MAP_SHARED, regionFd, blockOffset));
            check(block != MAP_FAILED, "map fixture block");
            return;
        }
        check(q.nscalars == 2, "window arguments");
        if (q.selector == GSI_GPU_UP_UNMAP) {
            check(block && q.a[0] == expectedAddress + blockOffset && q.a[1] == blockSize, "unmap block");
            check(munmap(block, blockSize) == 0, "unmap fixture");
            block = nullptr;
            return;
        }
        if (q.selector == GSI_GPU_UP_RESERVE) {
            size_t align = q.a[1];
            check(!slot && q.a[0] == size && align && !(align & (align - 1)) && align <= 65536,
                  "window size");
            reserved = size + align;
            slot = mmap(nullptr, reserved, PROT_NONE, MAP_ANONYMOUS | MAP_PRIVATE, -1, 0);
            check(slot != MAP_FAILED, "reserve in fixture");
            expectedAddress = (uintptr_t(slot) + align - 1) & ~(align - 1);
            a.nscalars = 1;
            a.a[0] = expectedAddress;
        } else {
            check(q.selector == GSI_GPU_UP_RELEASE && slot && q.a[0] == expectedAddress && q.a[1] == size,
                  "unexpected upcall");
            check(munmap(slot, reserved) == 0, "release fixture");
            slot = nullptr;
        }
    }
    gsi_gpu_msg call(uint16_t op, uint32_t selector = 0, uint32_t words = 0, uint32_t bytes = 0,
                     std::initializer_list<uint64_t> inputs = {}, const void *body = nullptr,
                     uint32_t length = 0, void *reply = nullptr) {
        gsi_gpu_msg q{};
        q.magic = GSI_GPU_MAGIC;
        q.op = op;
        q.selector = selector;
        q.client = id;
        q.pid = getpid();
        q.out_scalars = words;
        q.out_bytes = bytes;
        check(inputs.size() <= GSI_GPU_SCALARS && length <= GSI_GPU_STRUCT_MAX, "input batch");
        for (auto item : inputs)
            q.a[q.nscalars++] = item;
        q.bytes = length;
        for (int i = 0; i < 24; i++) {
            iovec vecs[] = {{&q, sizeof q}, {const_cast<void *>(body), q.bytes}};
            msghdr packet{};
            packet.msg_iov = vecs;
            packet.msg_iovlen = q.bytes ? 2 : 1;
            check(sendmsg(fd, &packet, MSG_NOSIGNAL) == ssize_t(sizeof q + q.bytes), "send");
            struct {
                gsi_gpu_msg h;
                RgfxDeviceInfo d;
            } response{};
            const auto n = recv(fd, &response, sizeof response, MSG_TRUNC);
            auto &m = response.h;
            check(n >= (ssize_t)sizeof m && m.magic == GSI_GPU_MAGIC, "read");
            if (m.op == GSI_GPU_RETURN) {
                check(m.client == id && m.ret == 0 && m.nscalars == words && m.bytes == bytes &&
                          n == ssize_t(sizeof m + bytes),
                      "client reply");
                if (reply) {
                    check(bytes && bytes <= sizeof response.d, "answer size");
                    memcpy(reply, &response.d, bytes);
                } else if (bytes)
                    check(bytes == sizeof response.d && response.d.version == RGFX_DEVICE_INFO_VERSION,
                          "query device info");
                return m;
            }
            if (m.op == GSI_GPU_AGAIN) {
                q = {};
                q.magic = GSI_GPU_MAGIC;
                q.op = GSI_GPU_GO_ON;
                continue;
            }
            check(m.op == GSI_GPU_UPCALL, "unknown server request");
            q = {};
            q.magic = GSI_GPU_MAGIC;
            q.op = GSI_GPU_UPRET;
            region(m, q);
        }
        check(false, "upcall count");
        return {};
    }
};

static bool corrupt = false;
static bool panel = false;
static const char *composition = nullptr;
#include "blit.hpp"

int main(int argc, char **argv) {
    setvbuf(stdout, nullptr, _IOLBF, 0);
    corrupt = argc == 2 && !strcmp(argv[1], "corrupt");
    const bool compact = corrupt || (argc == 2 && !strcmp(argv[1], "compact"));
    const bool small = compact || (argc == 2 && !strcmp(argv[1], "small"));
    if (argc == 2) {
        for (auto mode : {"layers", "fetch", "air", "export", "wide", "tall", "zero", "panel", "panel-wide"})
            if (!strcmp(argv[1], mode)) composition = mode;
    }
    check(argc == 1 || small || composition, "arguments");
    panel = composition && (!strcmp(composition, "panel") || !strcmp(composition, "panel-wide"));
    const unsigned ramBytes = (small ? 64u : 256u) << 20;
    char amount[16];
    snprintf(amount, sizeof amount, "%u", ramBytes);
    int setup[2], channel[2];
    for (auto *pair : {setup, channel})
        check(!socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, pair), "setup");
    int ram = ASharedMemory_create("lab-ram", ramBytes);
    check(ram >= 0, "RAM");
    pid_t child = fork();
    check(child >= 0, "fork");
    if (!child) {
        int a = handoff(setup[1]), b = handoff(channel[1]), c = handoff(ram);
        check(dup2(a, GSI_GPU_GPUD_SETUP_FD) >= 0 && dup2(b, GSI_GPU_GPUD_CHANNEL_FD) >= 0 && dup2(c, 7) >= 0,
              "channels");
        setenv("DARWIN_GPU", "reims", 1);
        const bool tiny = panel && !strcmp(composition, "panel");
        execl("./gpud-test", "gpud-test", "7", "0x80000000", amount, "1", tiny ? "320" : "3408",
              tiny ? "192" : "2272", (char *)nullptr);
        _exit(127);
    }
    close(ram);
    close(setup[1]);
    close(channel[1]);
    int regionFd;
    const auto bytes = hello(setup[0], regionFd);
    unsigned sessions = compact && !corrupt ? 2 : 1;
    for (unsigned n = 1; n <= sessions; n++) {
        Client c{channel[0], bytes, n, regionFd};
        if (compact) c.blockSize = 32u << 20;
        c.call(GSI_GPU_OPEN, kRgfxAccelUserClientType);
        auto feature = c.call(GSI_GPU_CALL, kRgfxAccelMethodFeatures, 3);
        check(feature.a[2] == kRgfxSelectorMap && (feature.a[0] & RGFX_FEATURE_SMALL_ID_CHUNKS),
              "feature negotiation");
        c.call(GSI_GPU_CALL, kRgfxAccelMethodDeviceInfo, 0, sizeof(RgfxDeviceInfo));
        auto ctx = c.call(GSI_GPU_CALL, kRgfxAccelMethodOpenContext, 7);
        check(c.slot && ctx.a[3] == c.expectedAddress && ctx.a[4] == bytes && ctx.a[5] != 0, "context");
        auto grant = c.call(GSI_GPU_CALL, kRgfxAccelMethodResourceIds, 2);
        check(grant.a[0] == 1 && grant.a[1] == RGFX_RESOURCE_ID_SMALL_CHUNK, "ids");
        blit(c, ctx, grant.a[0]);
        c.call(GSI_GPU_CLOSE);
        check(!c.slot && !c.block, "released");
        printf("closed %u %llu %llu\n", n, (unsigned long long)feature.a[2], (unsigned long long)grant.a[1]);
    }
    close(regionFd);
    close(channel[0]);
    close(setup[0]);
    int status;
    check(waitpid(child, &status, 0) == child && WIFEXITED(status) && !WEXITSTATUS(status), "server exit");
    printf("success %u\n", sessions);
}
