// Synthetic application data, private to this process. No device connection or IOKit client.
#import <Foundation/Foundation.h>
#import <IOSurface/IOSurface.h>
#import <Metal/Metal.h>
#include <algorithm>
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstring>
#include <future>
#include <string>
#include "RgfxRegion.hpp"
#include "RgfxUserClientABI.hpp"
#ifdef NDEBUG
#error This probe requires assertions.
#endif

using namespace std::chrono_literals;
thread_local unsigned tViewLocks = 0;
std::atomic<uint64_t> gLocksUnderView{}, gUnlockAsks{}, gUploadsMidWrite{}, gSyncsAtUnlock{};
static bool rgfxLogFirst(const char *) { std::abort(); }  // surface lock refusal fails the test
#define rgfxLogLine(...) std::abort()
#include "types.inc"
static CopyCount gUploads, gWriteBacks;
static uint64_t nowNs() { return 0; }  // disable only logging and timing
static void countCopy(CopyCount &c, uint64_t n, uint64_t) { c.count++; c.bytes += n; }
#include "copies.inc"
#include "shared.inc"

static uint64_t maximumOffer() {
    const bool g_batch = true;
    const uint64_t taken_ = UINT64_MAX;
    const uint32_t features_ext_ = UINT32_MAX;
    uint64_t out[3] = {};
#include "features.inc"
    return out[1];
}

// A one-writer, one-reader fixture for a single synthetic surface. This is not an iDroid host.
struct Fixture {
    std::mutex m;
    std::condition_variable cv;
    uint32_t id;
    bool pending = false, parked = false, done = false, active = false;
    bool denyNote = false, denyRead = false, denyWrite = false;
    int leases = 0;
    uint64_t sequence = 7;
};

#if PATCHED
static bool rgfxKextPrivateSurface(void *p, uint32_t id, unsigned op, uint64_t queue, uint64_t seq) {
    auto &f = *static_cast<Fixture *>(p);
    std::unique_lock guard(f.m);
    assert(id == f.id);
    switch (op) {
    case kRgfxPrivateSurfaceNote:
        assert(queue == 11 && seq == f.sequence && !f.pending);
        if (f.denyNote) return false;
        f.pending = true;
        return true;
    case kRgfxPrivateSurfaceRetire:
        assert(queue == 11 && seq == f.sequence && f.leases == 0);
        f.pending = false;
        f.cv.notify_all();
        return true;
    case kRgfxPrivateSurfaceRead:
        if (f.denyRead) return false;
        if (f.pending) {
            f.parked = true;
            f.cv.notify_all();
            assert(f.cv.wait_for(guard, 5s, [&] { return !f.pending; }));
        }
        ++f.leases;
        return true;
    case kRgfxPrivateSurfaceWriteBack:
        if (f.denyWrite) return false;
        ++f.leases;
        return true;
    case kRgfxPrivateSurfaceRelease:
        assert(f.leases > 0);
        --f.leases;
        return true;
    default:
        std::abort();
    }
}

static void attach(RgfxRegion *_region, Fixture *connContext, bool simulated) {
    struct Caps {
        uint64_t bits;
        uint64_t kextFeatures() const { return bits; }
    } _caps{maximumOffer() | (simulated ? uint64_t(kRgfxKextFeaturePrivateSurfaceSync) : 0)};
#include "gate.inc"
    connContext->active = _region->hasPrivateSurfaceSync();
    assert(connContext->active == simulated);
}
#endif

static void blit(id<MTLCommandQueue> q, id<MTLBuffer> dst, id<MTLBuffer> src, uint8_t value) {
    id<MTLCommandBuffer> cb = [q commandBuffer];
    id<MTLBlitCommandEncoder> encoder = [cb blitCommandEncoder];
    if (src) {
        [encoder copyFromBuffer:src sourceOffset:0 toBuffer:dst destinationOffset:0 size:dst.length];
    } else {
        [encoder fillBuffer:dst range:NSMakeRange(0, dst.length) value:value];
    }
    [encoder endEncoding];
    [cb commit];
    [cb waitUntilCompleted];
    assert(cb.status == MTLCommandBufferStatusCompleted && !cb.error);
}

static void scenario(id<MTLDevice> gpu, id<MTLCommandQueue> q, std::string mode) {
    NSDictionary *properties = @{
        (id)kIOSurfaceWidth: @64, (id)kIOSurfaceHeight: @16, (id)kIOSurfaceBytesPerElement: @4,
        (id)kIOSurfaceBytesPerRow: @256, (id)kIOSurfacePixelFormat: @(0x42475241)
    };
    IOSurfaceRef s = IOSurfaceCreate((__bridge CFDictionaryRef)properties);
    assert(s && IOSurfaceGetBytesPerRow(s) == 256 && IOSurfaceGetHeight(s) == 16);
    constexpr size_t length = 4096;
    auto cpu = [&](uint8_t value) {
        assert(IOSurfaceLock(s, 0, nullptr) == kIOReturnSuccess);
        std::memset(IOSurfaceGetBaseAddress(s), value, length);
        assert(IOSurfaceUnlock(s, 0, nullptr) == kIOReturnSuccess);
    };
    auto buffer = [&] {
        return [gpu newBufferWithLength:length options:MTLResourceStorageModeShared];
    };
    id<MTLBuffer> write = buffer(), read = buffer(), result = buffer();
    assert(write && read && result);
    auto sample = [&] {
        blit(q, result, read, 0);
        auto p = static_cast<const uint8_t *>(result.contents);
        assert(std::all_of(p, p + length, [p](uint8_t b) { return b == p[0]; }));
        return int(p[0]);
    };
    Fixture f;
    f.id = IOSurfaceGetID(s);
    RgfxRegion a(nullptr, 0), b(nullptr, 0);
#if PATCHED
    attach(&a, &f, mode != "stock");
    attach(&b, &f, mode != "stock");
#endif
    cpu(17);
    auto shadow = [&](RgfxRegion &region, id<MTLBuffer> buf) {
        auto view = std::make_shared<RgfxSurfaceShadow>();
        view->surface = s;
        view->surfaceId = f.id;
        view->block.ptr = static_cast<uint8_t *>(buf.contents);
        view->region = &region;
        view->planes.push_back({{256, 16, 4, 1, 1}, 256, 0});
        view->upload(true);
        return view;
    };
    auto writer = shadow(a, write), reader = shadow(b, read);
    assert(sample() == 17);
    std::vector<std::shared_ptr<void>> writes{writer};
    f.denyNote = mode == "deny_note";
    f.denyRead = mode == "deny_read";
    f.denyWrite = mode == "deny_write";
    bool registered = false;
#if PATCHED
    registered = rgfxIOSurfaceTrackPrivateWrites(writes, 11, f.sequence, true) && f.active;
#endif
    blit(q, write, nil, 84); // GPU has completed, but private bytes are not yet copied back.
    auto early = std::async(std::launch::async, [&] {
        reader->uploadIfChanged();
        std::lock_guard guard(f.m);
        f.done = true;
        f.cv.notify_all();
    });
    {
        std::unique_lock guard(f.m);
        assert(f.cv.wait_for(guard, 5s, [&] { return f.parked || f.done; }));
    }
    const uint32_t oldSeed = IOSurfaceGetSeed(s);
    auto finish = [&](bool success) {
#if PATCHED
        rgfxIOSurfaceWriteBack(writes, success);
        rgfxIOSurfaceTrackPrivateWrites(writes, 11, f.sequence, false);
#else
        rgfxIOSurfaceWriteBack(writes);
#endif
    };
    finish(true);
    early.get();
    const bool advanced = IOSurfaceGetSeed(s) != oldSeed;
    int first = sample();
    f.denyRead = false;
    reader->uploadIfChanged();
    int retry = sample();
    cpu(152);
    reader->uploadIfChanged();
    int rewrite = sample();
    // Exercise only the completion-status branch: no driver error is induced.
    f.denyNote = f.denyWrite = false;
    ++f.sequence;
#if PATCHED
    rgfxIOSurfaceTrackPrivateWrites(writes, 11, f.sequence, true);
#endif
    blit(q, write, nil, 230);
    finish(false);
    reader->uploadIfChanged();
    int failed = sample();
    assert(!f.pending && f.leases == 0 && !gLocksUnderView.load());
    std::printf("OBS %s %d %d %d %d %d %d %d %d\n", mode.c_str(), f.active, registered,
                f.parked, advanced, first, retry, rewrite, failed);
    CFRelease(s);
}

int main() {
    @autoreleasepool {
        id<MTLDevice> gpu = MTLCreateSystemDefaultDevice();
        id<MTLCommandQueue> q = [gpu newCommandQueue];
        assert(gpu && q);
        std::printf("OFFER %llu\n", (unsigned long long)maximumOffer());
        for (int i = 0; i < 8; i++) @autoreleasepool {
            scenario(gpu, q, "stock");
#if PATCHED
            for (auto test : {"simulated", "deny_note", "deny_read", "deny_write"})
                scenario(gpu, q, test);
#endif
        }
        std::puts("DONE");
    }
}
