// SPDX-License-Identifier: GPL-3.0-or-later
// Link with the pinned AOSP vkjson_instance.cc and NO Vulkan library. All Vulkan
// entry points here are synthetic. Only VkJsonGetDevice is called.
#include "vkjson.h"
#include <array>
#include <cstdio>
#include <cstring>
#include <set>

static bool first_only;
static unsigned calls;

VkResult vkEnumerateDeviceExtensionProperties(VkPhysicalDevice, const char *, uint32_t *count,
                                               VkExtensionProperties *out) {
    constexpr const char *names[] = {
        "VK_KHR_shader_float16_int8", "VK_EXT_line_rasterization", "VK_KHR_line_rasterization",
        "VK_EXT_robustness2", "VK_KHR_robustness2",
    };
    *count = sizeof(names) / sizeof(names[0]);
    if (out) {
        for (const auto *name : names) std::strcpy((out++)->extensionName, name);
    }
    return VK_SUCCESS;
}

void vkGetPhysicalDeviceProperties2(VkPhysicalDevice, VkPhysicalDeviceProperties2 *props) {
    props->properties.apiVersion = VK_API_VERSION_1_4;
}

void vkGetPhysicalDeviceFeatures2(VkPhysicalDevice, VkPhysicalDeviceFeatures2 *features) {
    ++calls;
    std::set<VkStructureType> seen;
    for (auto *p = static_cast<VkBaseOutStructure *>(features->pNext); p; p = p->pNext) {
        if (first_only && !seen.insert(p->sType).second) continue;
        switch (p->sType) {
        case VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_1_FEATURES:
            reinterpret_cast<VkPhysicalDeviceVulkan11Features *>(p)->shaderDrawParameters = VK_TRUE;
            break;
        case VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_2_FEATURES:
            reinterpret_cast<VkPhysicalDeviceVulkan12Features *>(p)->shaderInt8 = VK_TRUE;
            break;
        case VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_VULKAN_1_4_FEATURES:
            reinterpret_cast<VkPhysicalDeviceVulkan14Features *>(p)->bresenhamLines = VK_TRUE;
            break;
        case VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SHADER_FLOAT16_INT8_FEATURES:
            reinterpret_cast<VkPhysicalDeviceShaderFloat16Int8Features *>(p)->shaderInt8 = VK_TRUE;
            break;
        case VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_SHADER_DRAW_PARAMETERS_FEATURES:
            reinterpret_cast<VkPhysicalDeviceShaderDrawParametersFeatures *>(p)->shaderDrawParameters = VK_TRUE;
            break;
        case VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_LINE_RASTERIZATION_FEATURES:
            reinterpret_cast<VkPhysicalDeviceLineRasterizationFeatures *>(p)->bresenhamLines = VK_TRUE;
            break;
        case VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_ROBUSTNESS_2_FEATURES_KHR:
            reinterpret_cast<VkPhysicalDeviceRobustness2FeaturesKHR *>(p)->nullDescriptor = VK_TRUE;
            break;
        default: break;
        }
    }
}

// No extra data and no instance creation. Supply only the linkage AOSP expects.
VkResult vkEnumerateDeviceLayerProperties(VkPhysicalDevice, uint32_t *n, VkLayerProperties *) {
    *n = 0;
    return VK_SUCCESS;
}
void vkGetPhysicalDeviceMemoryProperties(VkPhysicalDevice, VkPhysicalDeviceMemoryProperties *) {}
void vkGetPhysicalDeviceQueueFamilyProperties(VkPhysicalDevice, uint32_t *n, VkQueueFamilyProperties *) {
    *n = 0;
}
void vkGetPhysicalDeviceFormatProperties(VkPhysicalDevice, VkFormat, VkFormatProperties *out) { *out = {}; }
void vkGetPhysicalDeviceExternalFenceProperties(VkPhysicalDevice, const VkPhysicalDeviceExternalFenceInfo *,
                                                VkExternalFenceProperties *) {}
void vkGetPhysicalDeviceExternalSemaphoreProperties(VkPhysicalDevice, const VkPhysicalDeviceExternalSemaphoreInfo *,
                                                    VkExternalSemaphoreProperties *) {}
VkResult vkEnumerateInstanceExtensionProperties(const char *, uint32_t *, VkExtensionProperties *) { return VK_ERROR_UNKNOWN; }
VkResult vkEnumerateInstanceLayerProperties(uint32_t *, VkLayerProperties *) { return VK_ERROR_UNKNOWN; }
VkResult vkCreateInstance(const VkInstanceCreateInfo *, const VkAllocationCallbacks *, VkInstance *) { return VK_ERROR_UNKNOWN; }
VkResult vkEnumeratePhysicalDevices(VkInstance, uint32_t *, VkPhysicalDevice *) { return VK_ERROR_UNKNOWN; }
VkResult vkEnumeratePhysicalDeviceGroups(VkInstance, uint32_t *, VkPhysicalDeviceGroupProperties *) { return VK_ERROR_UNKNOWN; }
VkResult vkEnumerateInstanceVersion(uint32_t *) { return VK_ERROR_UNKNOWN; }
void vkDestroyInstance(VkInstance, const VkAllocationCallbacks *) {}

int main() {
    for (bool first : {false, true}) {
        first_only = first;
        calls = 0;
        const auto d = VkJsonGetDevice(VK_NULL_HANDLE);
        // Each pair is ordered by the first call that queries both fields.
        const std::array<VkBool32, 8> pairs = {
            d.khr_shader_float16_int8.float16_int8_features_khr.shaderInt8,
            d.khr_shader_float16_int8.shader_float16_int8_features_khr.shaderInt8,
            d.khr_line_rasterization.line_rasterization_features_khr.bresenhamLines,
            d.ext_line_rasterization.line_rasterization_features_ext.bresenhamLines,
            d.shader_draw_parameters_features.shaderDrawParameters,
            d.shader_draw_parameter_features.shaderDrawParameters,
            d.khr_robustness2.robustness2_features_khr.nullDescriptor,
            d.ext_robustness2.robustness2_features_ext.nullDescriptor,
        };
        if (calls != 5 || !d.core11.features.shaderDrawParameters || !d.core12.features.shaderInt8 ||
            !d.core14.features.bresenhamLines || !d.shader_float16_int8_features.shaderInt8 ||
            !d.line_rasterization_features.bresenhamLines) return 1;
        std::printf("%s calls=%u", first ? "first" : "all", calls);
        for (size_t i = 0; i < pairs.size(); i += 2) {
            std::printf(" %u/%u", pairs[i], pairs[i + 1]);
            if (pairs[i] != VK_TRUE || pairs[i + 1] != (first ? VK_FALSE : VK_TRUE)) return 1;
        }
        std::puts("");
    }
}
