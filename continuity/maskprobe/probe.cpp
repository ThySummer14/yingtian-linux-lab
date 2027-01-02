// Ordinary, non-exportable Vulkan 1.1 resources. No surface or persistent identifiers.
#include <vulkan/vulkan.h>
#include <unistd.h>
#include <cinttypes>
#include <cstdio>
#include <cstring>
#include <vector>

static constexpr uint32_t SIDE = 128, BYTES = SIDE * SIDE * 4;
static constexpr VkFormat FORMAT = VK_FORMAT_R8G8B8A8_UNORM;
static constexpr VkImageUsageFlags IMAGE_USAGE =
    VK_IMAGE_USAGE_TRANSFER_SRC_BIT | VK_IMAGE_USAGE_TRANSFER_DST_BIT | VK_IMAGE_USAGE_SAMPLED_BIT;
enum Slot { STORAGE, UPLOAD, INDIRECT, INDIRECT_DST, TEXEL, DOWNLOAD, IMAGE, COUNT };
static constexpr const char *NAMES[COUNT] = {
    "storage", "upload", "indirect", "indirect_dst", "uniform_texel", "download", "image"
};
static constexpr uint32_t USAGE[COUNT] = {
    VK_BUFFER_USAGE_STORAGE_BUFFER_BIT, VK_BUFFER_USAGE_TRANSFER_SRC_BIT, VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT,
    VK_BUFFER_USAGE_INDIRECT_BUFFER_BIT | VK_BUFFER_USAGE_TRANSFER_DST_BIT,
    VK_BUFFER_USAGE_UNIFORM_TEXEL_BUFFER_BIT, VK_BUFFER_USAGE_TRANSFER_DST_BIT, IMAGE_USAGE
};

static void check(VkResult result, const char *stage) {
    if (result != VK_SUCCESS) throw stage;
}

struct Resource {
    VkBuffer buffer{};
    VkImage image{};
    VkMemoryRequirements req{};
    VkDeviceMemory memory{};
    bool dedicated{}, coherent{};
    int bound = -1;
};

struct Device {
    VkDevice dev{};
    VkQueue queue{};
    VkCommandPool pool{};
    VkPhysicalDeviceMemoryProperties table{};
    Resource resources[COUNT]{};
    int cpu = -1, download = -1, indirect_dst = -1;

    ~Device() {
        if (!dev) return;
        if (pool) {
            vkDeviceWaitIdle(dev);
            vkDestroyCommandPool(dev, pool, nullptr);
        }
        for (auto &r : resources) {
            if (r.buffer) vkDestroyBuffer(dev, r.buffer, nullptr);
            if (r.image) vkDestroyImage(dev, r.image, nullptr);
            if (r.memory) vkFreeMemory(dev, r.memory, nullptr);
        }
        vkDestroyDevice(dev, nullptr);
    }

    uint32_t init(VkPhysicalDevice gpu) {
        VkPhysicalDeviceProperties props{};
        vkGetPhysicalDeviceProperties(gpu, &props);
        if (props.apiVersion < VK_API_VERSION_1_1) throw "Vulkan 1.1 required";
        vkGetPhysicalDeviceMemoryProperties(gpu, &table);
        if (!table.memoryTypeCount || table.memoryTypeCount > 32) throw "invalid memory type count";
        VkImageFormatProperties fmt{};
        check(vkGetPhysicalDeviceImageFormatProperties(gpu, FORMAT, VK_IMAGE_TYPE_2D,
            VK_IMAGE_TILING_OPTIMAL, IMAGE_USAGE, 0, &fmt), "image format");
        if (fmt.maxExtent.width < SIDE || fmt.maxExtent.height < SIDE ||
            !(fmt.sampleCounts & VK_SAMPLE_COUNT_1_BIT)) throw "image limits";
        uint32_t n = 0, family = 0;
        vkGetPhysicalDeviceQueueFamilyProperties(gpu, &n, nullptr);
        std::vector<VkQueueFamilyProperties> queues(n);
        vkGetPhysicalDeviceQueueFamilyProperties(gpu, &n, queues.data());
        while (family < n && !(queues[family].queueFlags & VK_QUEUE_GRAPHICS_BIT)) ++family;
        if (family == n) throw "no graphics queue";
        float priority = 1;
        VkDeviceQueueCreateInfo q{};
        q.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO;
        q.queueFamilyIndex = family;
        q.queueCount = 1;
        q.pQueuePriorities = &priority;
        VkDeviceCreateInfo d{};
        d.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO;
        d.queueCreateInfoCount = 1;
        d.pQueueCreateInfos = &q;
        VkDevice created{};
        check(vkCreateDevice(gpu, &d, nullptr, &created), "create device");
        dev = created;
        vkGetDeviceQueue(dev, family, 0, &queue);
        return family;
    }

    void query(unsigned slot) {
        auto &r = resources[slot];
        VkMemoryDedicatedRequirements dedicated{};
        dedicated.sType = VK_STRUCTURE_TYPE_MEMORY_DEDICATED_REQUIREMENTS;
        VkMemoryRequirements2 out{};
        out.sType = VK_STRUCTURE_TYPE_MEMORY_REQUIREMENTS_2;
        out.pNext = &dedicated;
        if (slot == IMAGE) {
            VkImageCreateInfo i{};
            i.sType = VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO;
            i.imageType = VK_IMAGE_TYPE_2D;
            i.format = FORMAT;
            i.extent = {SIDE, SIDE, 1};
            i.arrayLayers = i.mipLevels = 1;
            i.samples = VK_SAMPLE_COUNT_1_BIT;
            i.tiling = VK_IMAGE_TILING_OPTIMAL;
            i.usage = IMAGE_USAGE;
            VkImage image{};
            check(vkCreateImage(dev, &i, nullptr, &image), "create image");
            r.image = image;
            VkImageMemoryRequirementsInfo2 in{};
            in.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_REQUIREMENTS_INFO_2;
            in.image = image;
            vkGetImageMemoryRequirements2(dev, &in, &out);
        } else {
            VkBufferCreateInfo b{};
            b.sType = VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO;
            b.size = BYTES;
            b.usage = USAGE[slot];
            VkBuffer buffer{};
            check(vkCreateBuffer(dev, &b, nullptr, &buffer), "create buffer");
            r.buffer = buffer;
            VkBufferMemoryRequirementsInfo2 in{};
            in.sType = VK_STRUCTURE_TYPE_BUFFER_MEMORY_REQUIREMENTS_INFO_2;
            in.buffer = buffer;
            vkGetBufferMemoryRequirements2(dev, &in, &out);
        }
        r.req = out.memoryRequirements;
        r.dedicated = dedicated.requiresDedicatedAllocation;
        if (!r.req.size || (!r.image && r.req.size < BYTES) || !r.req.alignment ||
            !r.req.memoryTypeBits || (uint64_t(r.req.memoryTypeBits) >> table.memoryTypeCount))
            throw "invalid requirements";
    }

    // Exclude lazy, protected, vendor-specific and unknown property bits. Intersect
    // each resource's own mask before preferring a coherent host-visible type.
    int select(const Resource &r) const {
        int fallback = -1;
        for (uint32_t i = 0; i < table.memoryTypeCount; ++i) {
            const auto flags = table.memoryTypes[i].propertyFlags;
            if (!(r.req.memoryTypeBits & (1u << i)) || (flags & ~15u)) continue;
            if (r.image) {
                if (flags & VK_MEMORY_PROPERTY_DEVICE_LOCAL_BIT) return int(i);
            } else if (flags & VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT) {
                if (flags & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT) return int(i);
                if (fallback < 0) fallback = int(i);
            }
        }
        return fallback;
    }

    bool bind(Resource &r) {
        const int i = select(r);
        if (i < 0) return false;
        if (!(r.req.memoryTypeBits & (1u << i)) || r.req.size > (16u << 20)) throw "allocation guard";
        VkMemoryDedicatedAllocateInfo dedicated{};
        dedicated.sType = VK_STRUCTURE_TYPE_MEMORY_DEDICATED_ALLOCATE_INFO;
        dedicated.image = r.image;
        dedicated.buffer = r.buffer;
        VkMemoryAllocateInfo a{};
        a.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO;
        if (r.dedicated) a.pNext = &dedicated;
        a.allocationSize = r.req.size;
        a.memoryTypeIndex = uint32_t(i);
        VkDeviceMemory memory{};
        check(vkAllocateMemory(dev, &a, nullptr, &memory), "allocate");
        r.memory = memory;
        if (r.image) check(vkBindImageMemory(dev, r.image, memory, 0), "bind image");
        else check(vkBindBufferMemory(dev, r.buffer, memory, 0), "bind buffer");
        r.bound = i;
        r.coherent = table.memoryTypes[i].propertyFlags & VK_MEMORY_PROPERTY_HOST_COHERENT_BIT;
        return true;
    }

    int mapped(const Resource &r, const unsigned char *pattern, bool write) {
        void *ptr = nullptr;
        check(vkMapMemory(dev, r.memory, 0, VK_WHOLE_SIZE, 0, &ptr), "map");
        VkMappedMemoryRange range{};
        range.sType = VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE;
        range.memory = r.memory;
        range.size = VK_WHOLE_SIZE;
        int diff = 0;
        VkResult rc = VK_SUCCESS;
        if (write) {
            std::memcpy(ptr, pattern, BYTES);
            if (!r.coherent) rc = vkFlushMappedMemoryRanges(dev, 1, &range);
        } else {
            if (!r.coherent) rc = vkInvalidateMappedMemoryRanges(dev, 1, &range);
            if (rc == VK_SUCCESS)
                for (unsigned i = 0; i < BYTES; ++i)
                    diff += static_cast<unsigned char *>(ptr)[i] != pattern[i];
        }
        vkUnmapMemory(dev, r.memory);
        check(rc, "host cache management");
        return diff;
    }

    VkCommandBuffer record(uint32_t family) {
        VkCommandPoolCreateInfo pc{};
        pc.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
        pc.queueFamilyIndex = family;
        VkCommandPool created{};
        check(vkCreateCommandPool(dev, &pc, nullptr, &created), "command pool");
        pool = created;
        VkCommandBufferAllocateInfo a{};
        a.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
        a.commandPool = pool;
        a.level = VK_COMMAND_BUFFER_LEVEL_PRIMARY;
        a.commandBufferCount = 1;
        VkCommandBuffer cmd{};
        check(vkAllocateCommandBuffers(dev, &a, &cmd), "command buffer");
        VkCommandBufferBeginInfo begin{};
        begin.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
        check(vkBeginCommandBuffer(cmd, &begin), "begin commands");
        VkImageMemoryBarrier b{};
        b.sType = VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER;
        b.srcQueueFamilyIndex = b.dstQueueFamilyIndex = VK_QUEUE_FAMILY_IGNORED;
        b.image = resources[IMAGE].image;
        b.subresourceRange = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
        b.oldLayout = VK_IMAGE_LAYOUT_UNDEFINED;
        b.newLayout = VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL;
        b.dstAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
        vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
                             0, 0, nullptr, 0, nullptr, 1, &b);
        VkBufferImageCopy copy{};
        copy.imageSubresource = {VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
        copy.imageExtent = {SIDE, SIDE, 1};
        vkCmdCopyBufferToImage(cmd, resources[UPLOAD].buffer, b.image, b.newLayout, 1, &copy);
        b.oldLayout = b.newLayout;
        b.newLayout = VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;
        b.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
        b.dstAccessMask = VK_ACCESS_TRANSFER_READ_BIT;
        vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_TRANSFER_BIT,
                             0, 0, nullptr, 0, nullptr, 1, &b);
        for (auto slot : {DOWNLOAD, INDIRECT_DST}) {
            if (resources[slot].bound >= 0)
                vkCmdCopyImageToBuffer(cmd, b.image, b.newLayout, resources[slot].buffer, 1, &copy);
        }
        VkMemoryBarrier host{};
        host.sType = VK_STRUCTURE_TYPE_MEMORY_BARRIER;
        host.srcAccessMask = VK_ACCESS_TRANSFER_WRITE_BIT;
        host.dstAccessMask = VK_ACCESS_HOST_READ_BIT;
        vkCmdPipelineBarrier(cmd, VK_PIPELINE_STAGE_TRANSFER_BIT, VK_PIPELINE_STAGE_HOST_BIT,
                             0, 1, &host, 0, nullptr, 0, nullptr);
        check(vkEndCommandBuffer(cmd), "end commands");
        return cmd;
    }

    void readback(uint32_t family) {
        if (bind(resources[INDIRECT])) cpu = 0;
        VkCommandBuffer cmd{};
        if (bind(resources[UPLOAD]) && bind(resources[IMAGE])) {
            if (bind(resources[DOWNLOAD])) download = 0;
            if (bind(resources[INDIRECT_DST])) indirect_dst = 0;
            if (download >= 0 || indirect_dst >= 0) cmd = record(family);
        }
        unsigned char pattern[BYTES];
        for (unsigned round = 0; round < 2; ++round) {
            for (unsigned i = 0; i < BYTES; ++i)
                pattern[i] = static_cast<unsigned char>((i * 73u + (i >> 8) * 29u) ^ (round * 255u));
            if (cpu >= 0) {
                mapped(resources[INDIRECT], pattern, true);
                cpu += mapped(resources[INDIRECT], pattern, false);
            }
            if (!cmd) continue;
            // Host flush precedes submission. Each call overwrites the whole image.
            mapped(resources[UPLOAD], pattern, true);
            VkSubmitInfo submit{};
            submit.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
            submit.commandBufferCount = 1;
            submit.pCommandBuffers = &cmd;
            check(vkQueueSubmit(queue, 1, &submit, VK_NULL_HANDLE), "submit");
            check(vkQueueWaitIdle(queue), "wait for transfers");
            if (download >= 0) download += mapped(resources[DOWNLOAD], pattern, false);
            if (indirect_dst >= 0) indirect_dst += mapped(resources[INDIRECT_DST], pattern, false);
        }
    }

    static void nullable(int value) {
        if (value < 0) std::printf("null");
        else std::printf("%d", value);
    }

    void print(unsigned index) const {
        std::printf("{\"index\":%u,\"propertyFlags\":[", index);
        for (unsigned i = 0; i < table.memoryTypeCount; ++i)
            std::printf("%s%u", i ? "," : "", table.memoryTypes[i].propertyFlags);
        std::printf("],\"resources\":{");
        for (unsigned i = 0; i < COUNT; ++i) {
            const auto &r = resources[i];
            std::printf("%s\"%s\":{\"usage\":%u,\"memoryTypeBits\":%u,\"size\":%" PRIu64
                        ",\"alignment\":%" PRIu64 ",\"requiresDedicated\":%s,\"bound\":",
                        i ? "," : "", NAMES[i], USAGE[i], r.req.memoryTypeBits,
                        r.req.size, r.req.alignment, r.dedicated ? "true" : "false");
            nullable(r.bound);
            std::printf("}");
        }
        std::printf("},\"different_bytes\":{\"indirect_cpu\":");
        nullable(cpu);
        std::printf(",\"image_to_download\":");
        nullable(download);
        std::printf(",\"image_to_indirect_dst\":");
        nullable(indirect_dst);
        std::puts("}}");
    }
};

int main(int argc, char **argv) {
    const bool readback = argc == 2 && !std::strcmp(argv[1], "--readback");
    if (argc != 1 && !readback) return 2;
    VkApplicationInfo app{};
    app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    app.apiVersion = VK_API_VERSION_1_1;
    VkInstanceCreateInfo ci{};
    ci.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    ci.pApplicationInfo = &app;
    VkInstance instance{};
    if (vkCreateInstance(&ci, nullptr, &instance) != VK_SUCCESS) return 2;
    int status = 0;
    try {
        uint32_t n = 0;
        check(vkEnumeratePhysicalDevices(instance, &n, nullptr), "device count");
        if (!n || n > 64) throw "unexpected device count";
        std::vector<VkPhysicalDevice> gpus(n);
        check(vkEnumeratePhysicalDevices(instance, &n, gpus.data()), "devices");
        std::printf("{\"schema\":1,\"page_bytes\":%ld,\"readback\":%s,\"devices\":%u}\n",
                    sysconf(_SC_PAGESIZE), readback ? "true" : "false", n);
        for (uint32_t i = 0; i < n; ++i) {
            Device d;
            uint32_t family = d.init(gpus[i]);
            for (unsigned j = 0; j < COUNT; ++j) d.query(j);
            if (readback) d.readback(family);
            d.print(i);
            if (d.cpu > 0 || d.download > 0 || d.indirect_dst > 0) status = 3;
        }
    } catch (const char *stage) {
        std::fprintf(stderr, "Vulkan check stopped: %s\n", stage);
        status = 2;
    }
    vkDestroyInstance(instance, nullptr);
    return status;
}
