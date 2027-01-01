// Android shell probe. No logical device, surface, GPU work, or persistent identifiers.
#include <vulkan/vulkan.h>
#include <unistd.h>
#include <algorithm>
#include <cstdio>
#include <cstring>
#include <vector>

// A fresh pNext chain of length one per call, including for promoted aliases.
// Two valid initial values distinguish an ignored output from a reported false.
template <class T>
static const char *read_bit(VkPhysicalDevice gpu, bool legal, VkStructureType type, VkBool32 T::*bit) {
    if (!legal) return "null";
    auto query = [&](VkBool32 seed) {
        T extra{};
        extra.sType = type;
        extra.*bit = seed;
        VkPhysicalDeviceFeatures2 features{};
        features.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_FEATURES_2;
        features.pNext = &extra;
        vkGetPhysicalDeviceFeatures2(gpu, &features);
        return extra.*bit;
    };
    const auto value = query(VK_FALSE);
    if (value != query(VK_TRUE) || value > VK_TRUE) return "null";
    return value ? "true" : "false";
}

static VkResult report(VkPhysicalDevice gpu, uint32_t index, uint32_t app_api) {
    VkPhysicalDeviceProperties p{};
    vkGetPhysicalDeviceProperties(gpu, &p);
    const uint32_t api = std::min(app_api, p.apiVersion);
    const bool v11 = api >= VK_API_VERSION_1_1;
    const bool v12 = api >= VK_API_VERSION_1_2;
    const bool v14 = api >= VK_API_VERSION_1_4;

    uint32_t count = 0;
    auto result = vkEnumerateDeviceExtensionProperties(gpu, nullptr, &count, nullptr);
    std::vector<VkExtensionProperties> extensions(result == VK_SUCCESS ? count : 0);
    if (!extensions.empty()) {
        result = vkEnumerateDeviceExtensionProperties(gpu, nullptr, &count, extensions.data());
        extensions.resize(result == VK_SUCCESS ? count : 0);
    }
    auto has = [&](const char *name) {
        return v11 && std::any_of(extensions.begin(), extensions.end(), [&](const auto &ext) {
            return !std::strcmp(ext.extensionName, name);
        });
    };

    VkPhysicalDeviceDriverProperties driver{};
    if (v12 || has(VK_KHR_DRIVER_PROPERTIES_EXTENSION_NAME)) {
        driver.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES;
        VkPhysicalDeviceProperties2 props{};
        props.sType = VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2;
        props.pNext = &driver;
        vkGetPhysicalDeviceProperties2(gpu, &props);
    }
    std::printf("{\"kind\":\"gpu\",\"index\":%u,\"vendorID\":%u,\"apiVersion\":%u,"
                "\"driverVersion\":%u,\"driverID\":", index, p.vendorID, p.apiVersion, p.driverVersion);
    if (driver.driverID) std::printf("%u", unsigned(driver.driverID));
    else std::printf("null");

    std::printf(",\"shaderInt8\":{\"core12\":%s,\"single\":%s,\"KHR\":%s}",
        read_bit(gpu, v12, VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES,
                 &VkPhysicalDeviceVulkan12Features::shaderInt8),
        read_bit(gpu, v12, VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SHADER_FLOAT16_INT8_FEATURES,
                 &VkPhysicalDeviceShaderFloat16Int8Features::shaderInt8),
        read_bit(gpu, has(VK_KHR_SHADER_FLOAT16_INT8_EXTENSION_NAME),
                 VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SHADER_FLOAT16_INT8_FEATURES_KHR,
                 &VkPhysicalDeviceShaderFloat16Int8FeaturesKHR::shaderInt8));
    std::printf(",\"bresenhamLines\":{\"core14\":%s,\"single\":%s,\"KHR\":%s,\"EXT\":%s}",
        read_bit(gpu, v14, VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_4_FEATURES,
                 &VkPhysicalDeviceVulkan14Features::bresenhamLines),
        read_bit(gpu, v14, VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_LINE_RASTERIZATION_FEATURES,
                 &VkPhysicalDeviceLineRasterizationFeatures::bresenhamLines),
        read_bit(gpu, has(VK_KHR_LINE_RASTERIZATION_EXTENSION_NAME),
                 VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_LINE_RASTERIZATION_FEATURES_KHR,
                 &VkPhysicalDeviceLineRasterizationFeaturesKHR::bresenhamLines),
        read_bit(gpu, has(VK_EXT_LINE_RASTERIZATION_EXTENSION_NAME),
                 VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_LINE_RASTERIZATION_FEATURES_EXT,
                 &VkPhysicalDeviceLineRasterizationFeaturesEXT::bresenhamLines));
    // The aggregate Vulkan11Features structure itself was introduced in Vulkan 1.2.
    std::printf(",\"shaderDrawParameters\":{\"core11\":%s,\"single\":%s}}\n",
        read_bit(gpu, v12, VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES,
                 &VkPhysicalDeviceVulkan11Features::shaderDrawParameters),
        read_bit(gpu, v11, VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SHADER_DRAW_PARAMETERS_FEATURES,
                 &VkPhysicalDeviceShaderDrawParametersFeatures::shaderDrawParameters));
    return result;
}

int main() {
    const long page = sysconf(_SC_PAGESIZE);
    std::printf("{\"kind\":\"host\",\"page_size\":");
    if (page > 0) std::printf("%ld", page);
    else std::printf("null");
    uint32_t loader = VK_API_VERSION_1_0;
    auto enumerate = reinterpret_cast<PFN_vkEnumerateInstanceVersion>(
        vkGetInstanceProcAddr(nullptr, "vkEnumerateInstanceVersion"));
    VkResult result = enumerate ? enumerate(&loader) : VK_SUCCESS;
    std::printf(",\"loaderVersion\":");
    if (result == VK_SUCCESS) std::printf("%u", loader);
    else std::printf("null");
    VkApplicationInfo app{};
    app.sType = VK_STRUCTURE_TYPE_APPLICATION_INFO;
    app.pApplicationName = "feature-probe";
    // From Vulkan 1.1, the instance and physical device version ceilings are independent.
    app.apiVersion = result == VK_SUCCESS && loader >= VK_API_VERSION_1_1
                         ? VK_API_VERSION_1_4 : VK_API_VERSION_1_0;
    VkInstanceCreateInfo info{};
    info.sType = VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO;
    info.pApplicationInfo = &app;
    VkInstance instance = VK_NULL_HANDLE;
    if (result == VK_SUCCESS) result = vkCreateInstance(&info, nullptr, &instance);
    uint32_t count = 0;
    const bool created = result == VK_SUCCESS;
    if (created) result = vkEnumeratePhysicalDevices(instance, &count, nullptr);
    std::vector<VkPhysicalDevice> devices(result == VK_SUCCESS ? count : 0);
    if (!devices.empty()) result = vkEnumeratePhysicalDevices(instance, &count, devices.data());
    if (result == VK_SUCCESS) {
        std::printf(",\"device_count\":%u}\n", count);
        for (uint32_t i = 0; i < count; ++i) {
            const auto ext = report(devices[i], i, app.apiVersion);
            if (ext != VK_SUCCESS) result = ext;
        }
    } else {
        std::puts(",\"device_count\":null}");
    }
    if (created) vkDestroyInstance(instance, nullptr);
    if (result != VK_SUCCESS) std::fprintf(stderr, "Vulkan result %d\n", int(result));
    return result != VK_SUCCESS || page <= 0 ? 2 : 0;
}
