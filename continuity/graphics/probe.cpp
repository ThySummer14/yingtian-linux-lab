// Small Android-only consumer of the pinned Arcturus Vulkan replay API.
// Input is the bounded synthetic batch built by scenes.py in the lab.
#include "vulkan/driver/replay.hpp"
#include "vulkan/driver/driver.hpp"
#include <android/hardware_buffer.h>
#include <cerrno>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#ifdef HXNU_COMMON_ENGINE
namespace vk = gpu::engine::vulkan;
#else
namespace vk = arcturus::engine::vulkan;
#endif

static int replay(vk::Link &link, const char *file) {
    std::vector<uint8_t> input;
    FILE *f = fopen(file, "rb");
    if (!f) return 3;
    long length = fseek(f, 0, SEEK_END) ? -1 : ftell(f);
    if (length <= 0 || length > 32 * 1024 * 1024 || fseek(f, 0, SEEK_SET)) {
        fclose(f);
        return 3;
    }
    input.resize(length);
    const auto n = fread(input.data(), 1, input.size(), f);
    const bool complete = n == input.size() && !ferror(f);
    fclose(f);
    if (!complete || n == 0) return 3;
    unsigned seen = 0;
    bool exact = true;
    std::string error;
    bool ok = vk::replay(
        input, link,
        [&](const vk::Verdict &v) {
            ++seen;
            printf("scene %s %llu %llu %llu %u %d\n", v.scene.c_str(), (unsigned long long)v.words,
                   (unsigned long long)v.near, (unsigned long long)v.far, v.lanes, int(!v.refused.empty()));
            if (!v.refused.empty()) fprintf(stderr, "refused %.160s\n", v.refused.c_str());
            if (!v.first.empty()) fprintf(stderr, "different %.125s\n", v.first.c_str());
            exact = exact && v.words != 0 && !v.near && !v.far && !v.lanes && v.refused.empty();
        },
        &error);
    if (!ok) fprintf(stderr, "replay %.160s\n", error.c_str());
    return !ok || !seen ? 3 : exact ? 0 : 2;
}

#include "paired.hpp"

// Report API return values directly. A stale errno from another call is
// not evidence of a permissions problem. No raw descriptor probing.
static void allocation(const char *name, uint32_t width, uint32_t height, uint32_t format, uint64_t usage) {
    AHardwareBuffer_Desc d{};
    d.width = width;
    d.height = height;
    d.layers = 1;
    d.format = format;
    d.usage = usage;
    AHardwareBuffer *b = nullptr;
    int supported = AHardwareBuffer_isSupported(&d);
    int result = AHardwareBuffer_allocate(&d, &b);
    printf("buffer %s %d %d\n", name, supported, result);
    if (b) AHardwareBuffer_release(b);
}

int main(int argc, char **argv) {
    if (argc == 2 && !strcmp(argv[1], "buffers")) {
        constexpr auto cpu = AHARDWAREBUFFER_USAGE_CPU_READ_OFTEN | AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN;
        constexpr auto gpu = AHARDWAREBUFFER_USAGE_GPU_DATA_BUFFER;
        constexpr auto rare = AHARDWAREBUFFER_USAGE_CPU_READ_RARELY | AHARDWAREBUFFER_USAGE_CPU_WRITE_RARELY;
        constexpr auto blob = AHARDWAREBUFFER_FORMAT_BLOB;
        allocation("texture", 128, 128, AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM,
                   cpu | AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE);
        allocation("blob-cpu", 65536, 1, blob, cpu);
        allocation("blob-data", 65536, 1, blob, gpu | cpu);
        allocation("blob-often", 32u << 20, 1, blob, gpu | cpu);
        allocation("blob-rare", 32u << 20, 1, blob, gpu | rare);
        return 0;
    }
    if (argc != 3) return 3;
    std::string error;
    const std::string mode = argv[1];
    if (mode == "paired") return paired::run(argv[2], paired::block);
    if (mode == "panel") return paired::run(argv[2], paired::panel);
    if (mode != "local") return 3;
    auto link = vk::openDriver(nullptr, true, &error);
    if (!link) {
        fprintf(stderr, "device %.160s\n", error.c_str());
        return 1;
    }
    printf("backend %s\n", link->device());
    return replay(*link, argv[2]);
}
