// One synthetic allocation, two related processes, no daemon.
// Only the CPUs access this Android shared memory. The worker owns its Vulkan
// allocation. Two full copies per submission are deliberate and measurable.
#pragma once
#include <android/sharedmem.h>
#include <sys/mman.h>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <string>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>
#include <vector>

namespace paired {
constexpr size_t block = 65536;
constexpr size_t panel = ((3408u * 2272 * 4 + block - 1) / block) * block;
constexpr size_t maxWords = 65536;

inline bool exchange(int fd, void *data, size_t count, bool sendData) {
    auto *p = static_cast<uint8_t *>(data);
    while (count) {
        ssize_t n = sendData ? send(fd, p, count, MSG_NOSIGNAL) : recv(fd, p, count, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return false;
        p += n;
        count -= n;
    }
    return true;
}

struct Hello {
    vk::Caps caps{};
    uint32_t slot{};
    char name[120]{};
};

// A fresh child with no inherited driver, Android graphics session or shader.
inline int worker(int fd, void *shared, size_t bytes) {
    std::string why;
    auto driver = vk::openDriver(nullptr, true, &why);
    if (!driver) {
        fprintf(stderr, "open %.160s\n", why.c_str());
        return 12;
    }
    Hello hello{};
    hello.caps = driver->caps();
    snprintf(hello.name, sizeof hello.name, "%s", driver->device());
    auto *memory = driver->allocate(bytes, &hello.slot);
    if (!memory || !exchange(fd, &hello, sizeof hello, true)) return 13;
    for (;;) {
        uint32_t count;
        if (!exchange(fd, &count, sizeof count, false)) return 14;
        if (!count) break;
        if (count > maxWords) return 15;
        std::vector<uint64_t> words(count);
        if (!exchange(fd, words.data(), count * 8, false)) return 16;
        memcpy(memory, shared, bytes);
        vk::Stream stream;
        stream.take(words.data(), count);
        if (!driver->play({&stream}, &why)) {
            fprintf(stderr, "worker %.160s\n", why.c_str());
            return 17;
        }
        memcpy(shared, memory, bytes);
        if (!exchange(fd, &count, sizeof count, true)) return 18;
    }
    driver->release(hello.slot);
    return 0;
}

class Sender final : public vk::Link {
    int fd;
    void *shared;
    size_t bytes;
    bool live = false;
    Hello hello{};

  public:
    size_t completed = 0;
    Sender(int socket, void *mapping, size_t size) : fd(socket), shared(mapping), bytes(size) {}
    bool connect() { return exchange(fd, &hello, sizeof hello, false); }
    const char *device() const override { return hello.name; }
    const vk::Caps &caps() const override { return hello.caps; }
    bool sharesAddresses() const override { return false; }
    void *allocate(uint64_t size, uint32_t *name) override {
        if (size != bytes || live) return nullptr;
        live = true;
        *name = hello.slot;
        return shared;
    }
    void release(uint32_t name) override {
        if (name == hello.slot) live = false;
    }
    bool play(const std::vector<const vk::Stream *> &streams, std::string *why) override {
        if (!live || streams.size() != 1) return false;
        auto words = streams[0]->words();
        if (words.empty() || words.size() > maxWords) return false;
        uint32_t count = words.size(), reply = 0;
        if (exchange(fd, &count, sizeof count, true) && exchange(fd, words.data(), count * 8, true) &&
            exchange(fd, &reply, sizeof reply, false) && reply == count) {
            ++completed;
            return true;
        }
        *why = "paired transfer failed";
        return false;
    }
};

inline int run(const char *file, size_t size) {
    int slot = ASharedMemory_create("hxnu-lab", size);
    if (slot < 0) return 4;
    void *shared = mmap(nullptr, size, PROT_READ | PROT_WRITE, MAP_SHARED, slot, 0);
    close(slot);
    if (shared == MAP_FAILED) return 4;
    int fd[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, fd)) {
        munmap(shared, size);
        return 4;
    }
    pid_t child = fork();
    if (child < 0) {
        close(fd[0]);
        close(fd[1]);
        munmap(shared, size);
        return 4;
    }
    if (!child) {
        close(fd[0]);
        _exit(worker(fd[1], shared, size));
    }
    close(fd[1]);
    Sender sender(fd[0], shared, size);
    int result = 4;
    if (sender.connect()) {
        printf("backend %s\n", sender.device());
        result = replay(sender, file);
        printf("paired %zu %zu\n", sender.completed, sender.completed * size * 2);
        uint32_t end = 0;
        if (!exchange(fd[0], &end, sizeof end, true)) result = 4;
    }
    close(fd[0]);
    int status;
    pid_t ended;
    do {
        ended = waitpid(child, &status, 0);
    } while (ended < 0 && errno == EINTR);
    munmap(shared, size);
    if (ended != child || !WIFEXITED(status)) return 4;
    if (WEXITSTATUS(status)) {
        fprintf(stderr, "worker status %d\n", WEXITSTATUS(status));
        return 4;
    }
    return result;
}
} // namespace paired
