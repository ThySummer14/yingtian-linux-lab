// In the software server's test identity, ask Vulkan for an exportable DMA-BUF.
// No input, disk or external handle is imported. The new descriptor is closed here.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <vulkan/vulkan.h>

static void ok(VkResult code) {
    if (code != VK_SUCCESS) {
        fprintf(stderr, "Vulkan setup error %d\n", (int)code);
        exit(2);
    }
}

int main(void) {
    VkApplicationInfo app = {.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO, .apiVersion = VK_API_VERSION_1_1};
    VkInstanceCreateInfo create = {.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo = &app};
    VkInstance instance;
    ok(vkCreateInstance(&create, NULL, &instance));
    uint32_t count = 1;
    VkPhysicalDevice gpu;
    ok(vkEnumeratePhysicalDevices(instance, &count, &gpu));
    if (count != 1) return 3;
    VkPhysicalDeviceProperties props;
    vkGetPhysicalDeviceProperties(gpu, &props);
    if (props.deviceType != VK_PHYSICAL_DEVICE_TYPE_CPU) return 4;

    uint32_t num = 0;
    ok(vkEnumerateDeviceExtensionProperties(gpu, NULL, &num, NULL));
    VkExtensionProperties *ext = calloc(num, sizeof(*ext));
    if (!ext) return 5;
    ok(vkEnumerateDeviceExtensionProperties(gpu, NULL, &num, ext));
    const char *names[] = {VK_KHR_EXTERNAL_MEMORY_FD_EXTENSION_NAME, VK_EXT_EXTERNAL_MEMORY_DMA_BUF_EXTENSION_NAME};
    int enabled = 0;
    for (uint32_t i = 0; i < num; i++)
        for (int k = 0; k < 2; k++) if (strcmp(names[k], ext[i].extensionName) == 0) enabled++;
    free(ext);
    const char *outcome = "unavailable";
    if (enabled == 2) {
        float priority = 1.f;
        VkDeviceQueueCreateInfo queue = {.sType = VK_STRUCTURE_TYPE_DEVICE_QUEUE_CREATE_INFO,
            .queueCount = 1, .pQueuePriorities = &priority};
        VkDeviceCreateInfo request = {.sType = VK_STRUCTURE_TYPE_DEVICE_CREATE_INFO,
            .queueCreateInfoCount = 1, .pQueueCreateInfos = &queue,
            .enabledExtensionCount = 2, .ppEnabledExtensionNames = names};
        VkDevice device;
        ok(vkCreateDevice(gpu, &request, NULL, &device));
        PFN_vkGetMemoryFdKHR export = (PFN_vkGetMemoryFdKHR)vkGetDeviceProcAddr(device, "vkGetMemoryFdKHR");
        if (!export) return 6;
        VkExportMemoryAllocateInfo share = {.sType = VK_STRUCTURE_TYPE_EXPORT_MEMORY_ALLOCATE_INFO,
            .handleTypes = VK_EXTERNAL_MEMORY_HANDLE_TYPE_DMA_BUF_BIT_EXT};
        VkMemoryAllocateInfo alloc = {.sType = VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,
            .pNext = &share, .allocationSize = 65536, .memoryTypeIndex = 0};
        VkDeviceMemory memory;
        outcome = "allocation refused";
        if (vkAllocateMemory(device, &alloc, NULL, &memory) == VK_SUCCESS) {
            VkMemoryGetFdInfoKHR query = {.sType = VK_STRUCTURE_TYPE_MEMORY_GET_FD_INFO_KHR,
                .memory = memory, .handleType = VK_EXTERNAL_MEMORY_HANDLE_TYPE_DMA_BUF_BIT_EXT};
            int fd = -1;
            outcome = "export refused";
            if (export(device, &query, &fd) == VK_SUCCESS && fd >= 0) {
                outcome = "exported";
                close(fd);
            }
            vkFreeMemory(device, memory, NULL);
        }
        vkDestroyDevice(device, NULL);
    }
    vkDestroyInstance(instance, NULL);
    puts(outcome);
    return 0;
}
