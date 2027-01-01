// The serializer, transport structs, ring, SizeAsker and upstream unit test are all upstream code.
#include "RgfxSerializer.hpp"
#include "rgfx_test_ring.hpp"
#include "case.inc"

int main() {
    test_heap_texture_size_query();
    for (const auto status : {RGFX_STATUS_OK, RGFX_STATUS_REFUSED, RGFX_STATUS_INVALID_ARGUMENT, -1}) {
        TestRing ring(0x4000);
        RgfxRingWriter writer(ring.base(), ring.dataSize, RGFX_CONTROL_RING_ID, TestRing::doorbell, nullptr);
        RgfxIdSpace ids;
        RgfxSerializer serializer(writer, ids);
        SizeAsker reply;
        serializer.setAsker(&SizeAsker::ask, &reply);
        RgfxTextureDescriptor d{};
        d.pixel_format = 70;
        d.texture_type = 2;
        d.width = d.height = 256;
        d.depth = d.mipmap_level_count = d.array_length = d.sample_count = 1;
        uint64_t size = 1, align = 1;
        reply.answers = status != -1;
        reply.status = status;
        bool first = serializer.heapTextureSizeAndAlign(d, &size, &align);
        reply.answers = true;
        reply.status = RGFX_STATUS_OK;
        bool second = serializer.heapTextureSizeAndAlign(d, &size, &align);
        CHECK(first == (status == RGFX_STATUS_OK));
        CHECK(second ? (size == 264192 && align == 128) : (size == 1 && align == 1));
        const char *name = status == -1 ? "no_reply" : status == RGFX_STATUS_OK ? "ok" :
                           status == RGFX_STATUS_REFUSED ? "refused" : "invalid";
        std::printf("%s %d %d %d\n", name, first, second, reply.calls);
    }
}
