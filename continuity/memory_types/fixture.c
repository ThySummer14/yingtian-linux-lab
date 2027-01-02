// Offline memory-type arithmetic with Vulkan data structures, not a Vulkan loader or driver.
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <vulkan/vulkan_core.h>

enum { VKB_MEM_NONE = 0, VKB_CACHED_WSI = 1, VKB_CACHED_APPS = 2, PROBE_USAGES = 1 };
typedef struct {
    VkPhysicalDeviceMemoryProperties client_mem, server_mem;
    struct {
        uint32_t strategy, shareable_types, coherent_types, image_types, dl_types, cached_flags, cached_types;
    } info;
    struct { uint32_t server_type, shared, cached; } type_map[VK_MAX_MEMORY_TYPES];
    uint32_t heap_map[VK_MAX_MEMORY_HEAPS];
    int readback_type;
} vkb_physdev;
typedef struct { vkb_physdev *pd; } vkb_device;
typedef struct { VkPhysicalDeviceMemoryProperties mp; int nclasses; uint32_t classes[16]; } selftest;
typedef struct { VkMemoryPropertyFlags flags; uint32_t heap; } imit_type;

// Use the supplied resource masks as the whole probe set. An extra driver query is an error.
#define buffer_bits(...) (abort(), 0u)
#define fake_lazy() 0
#define lazy_imitated(f) 0
#define cap_heaps(pd) ((void)0)
#define getenv(name) NULL
#define VKB_DBG(...) ((void)0)
#define VKB_INFO(...) ((void)0)
#define VKB_ONCE(...) ((void)0)

#include "selection.inc"

#ifdef HAVE_PROBE
// Separate upstream synthetic predictions from the four fixed inputs fed to the bridge.
static void upstream_model(const uint32_t *flags, size_t size) {
    if (sizeof(imit_xring) / sizeof(imit_xring[0]) != size) abort();
    for (size_t i = 0; i < size; ++i)
        if (imit_xring[i].flags != flags[i] || imit_xring[i].heap != (i == 21)) abort();
    VkExternalMemoryBufferCreateInfo ext = {
        .sType = VK_STRUCTURE_TYPE_EXTERNAL_MEMORY_BUFFER_CREATE_INFO,
        .handleTypes = VK_EXTERNAL_MEMORY_HANDLE_TYPE_DMA_BUF_BIT_EXT
    };
    VkBufferCreateInfo ci = {.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, .size = 65536};
    VkBufferUsageFlags usages[] = {
        VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,
        VK_BUFFER_USAGE_TRANSFER_SRC_BIT,
        VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT,
        VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT | VK_BUFFER_USAGE_TRANSFER_DST_BIT,
        VK_BUFFER_USAGE_UNIFORM_TEXEL_BUFFER_BIT
    };
    printf("model %x", imit_image_bits());
    for (int external = 0; external <= 1; ++external) {
        ci.pNext = external ? &ext : NULL;
        for (size_t i = 0; i < sizeof(usages) / sizeof(usages[0]); ++i) {
            ci.usage = usages[i];
            printf(" %x", imit_buffer_bits(&ci));
        }
    }
    puts("");
}
#endif

static void describe(const vkb_physdev *pd) {
    printf("table %x", pd->info.dl_types);
    for (uint32_t i = 0; i < pd->client_mem.memoryTypeCount; ++i) {
        printf(" %u:%x:%u", pd->type_map[i].server_type, pd->client_mem.memoryTypes[i].propertyFlags,
               pd->type_map[i].shared);
    }
    puts("");
}

int main(void) {
    // flags and masks come from the public October 20 table, including type 1 = 0xb.
    const uint32_t flags[] = {DRIVER_FLAGS};
    const uint32_t resources[] = {RESOURCE_MASKS};
    const uint32_t shared = 1u << 14;
#ifdef HAVE_PROBE
    upstream_model(flags, sizeof(flags) / sizeof(flags[0]));
#endif
    // Baseline, variant of the comment's prose, no sharing strategy, no coherence promotion.
    for (int mode = 0; mode < 4; ++mode) {
        vkb_physdev pd = {0};
        vkb_device device = {&pd};
        pd.server_mem.memoryHeapCount = 2; // synthetic heap numbers only, no allocation or budget
        pd.server_mem.memoryTypeCount = sizeof(flags) / sizeof(flags[0]);
        for (unsigned i = 0; i < pd.server_mem.memoryTypeCount; ++i) {
            pd.server_mem.memoryTypes[i].propertyFlags = mode == 1 && i == 1 ? 7 : flags[i];
            pd.server_mem.memoryTypes[i].heapIndex = i == 21;
        }
        pd.info.strategy = mode == 2 ? VKB_MEM_NONE : 1;
        pd.info.shareable_types = shared;
        pd.info.coherent_types = mode == 3 ? 0 : shared;
        pd.info.image_types = resources[0];
#ifdef HAVE_PROBE
        selftest st = {.mp = pd.server_mem, .nclasses = 4};
        memcpy(st.classes, resources, sizeof(resources));
        pd.info.dl_types = probe_dl_types(&st, resources[0], 0, 1);
#endif
        build_memory_model(&pd);
        describe(&pd);
        for (int i = 0; i < 8; ++i) {
            int allow_shared = i != 0 && i != 4 && i != 5;
            uint32_t bits = i < 4 ? resources[i] : i < 6 ? resources[i - 2] : i == 6 ? 4u : 0u;
            VkMemoryRequirements r = {.memoryTypeBits = bits};
            if (i == 0) fix_reqs(&device, &r, allow_shared);
            else BUFFER_REQS(&device, &r, allow_shared);
            printf("%x %x\n", bits, r.memoryTypeBits);
        }
    }
    return 0;
}
