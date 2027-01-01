// SPDX-License-Identifier: GPL-3.0-or-later
// Enumerate capabilities only. No device UUIDs, caches or display are requested.
#include <stdio.h>
#include <string.h>
#include <dlfcn.h>
#include <vulkan/vulkan_core.h>
int main(int argc, char **argv) {
    if (argc != 2) return 1;
    void *lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
    if (!lib) return 2;
    PFN_vkGetInstanceProcAddr get = (PFN_vkGetInstanceProcAddr)dlsym(lib, "vkGetInstanceProcAddr");
    if (!get) return 3;
    PFN_vkCreateInstance create = (PFN_vkCreateInstance)get(NULL, "vkCreateInstance");
    VkApplicationInfo app = {.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO, .pApplicationName="ylab", .apiVersion=VK_API_VERSION_1_3};
    VkInstanceCreateInfo ci = {.sType=VK_STRUCTURE_TYPE_INSTANCE_CREATE_INFO, .pApplicationInfo=&app};
#if defined(__ANDROID__)
    app.apiVersion = VK_API_VERSION_1_1;
    PFN_vkEnumerateInstanceVersion version=(PFN_vkEnumerateInstanceVersion)get(NULL,"vkEnumerateInstanceVersion");
    uint32_t loader=0;
    if (version && version(&loader)==VK_SUCCESS && loader>=VK_API_VERSION_1_2)
        app.apiVersion=VK_API_VERSION_1_2;
#else
    const char *portability = "VK_KHR_portability_enumeration";
    ci.flags = VK_INSTANCE_CREATE_ENUMERATE_PORTABILITY_BIT_KHR;
    ci.enabledExtensionCount = 1;
    ci.ppEnabledExtensionNames = &portability;
#endif
    VkInstance inst;
    if (!create || create(&ci,NULL,&inst)!=VK_SUCCESS) return 4;
    PFN_vkEnumeratePhysicalDevices list=(PFN_vkEnumeratePhysicalDevices)get(inst,"vkEnumeratePhysicalDevices");
    PFN_vkGetPhysicalDeviceProperties props=(PFN_vkGetPhysicalDeviceProperties)get(inst,"vkGetPhysicalDeviceProperties");
    PFN_vkDestroyInstance end=(PFN_vkDestroyInstance)get(inst,"vkDestroyInstance");
    VkPhysicalDevice devices[8];
    uint32_t n=8;
    if (!list || !props || !end || list(inst,&n,devices)!=VK_SUCCESS || !n) return 5;
    for(uint32_t i=0;i<n;++i) {
        VkPhysicalDeviceProperties p;
        props(devices[i],&p);
        PFN_vkGetPhysicalDeviceProperties2 more=(PFN_vkGetPhysicalDeviceProperties2)get(inst,"vkGetPhysicalDeviceProperties2");
        if (more && app.apiVersion>=VK_API_VERSION_1_2 && p.apiVersion>=VK_API_VERSION_1_2) {
            VkPhysicalDeviceDriverProperties driver={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_DRIVER_PROPERTIES};
            VkPhysicalDeviceProperties2 p2={.sType=VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_PROPERTIES_2,.pNext=&driver};
            more(devices[i],&p2);
            const char expected[]="v1.r56p0-15bet0.62068c9e2b6dab93feff4ddf773d9a12";
            const int exact=driver.driverID==VK_DRIVER_ID_ARM_PROPRIETARY &&
                p2.properties.driverVersion==0x0e000000u && !memcmp(driver.driverInfo,expected,sizeof expected);
            // Report the public numeric properties and exact-match bit, never the raw driver string.
            printf("LAB_DRIVER\t%u\t%u\t%d\n",(unsigned)driver.driverID,p2.properties.driverVersion,exact);
        }
        printf("LAB_VK\t%s\t%u\t%u.%u.%u\t%u\t%u\n",p.deviceName,p.deviceType,
            VK_API_VERSION_MAJOR(p.apiVersion),VK_API_VERSION_MINOR(p.apiVersion),VK_API_VERSION_PATCH(p.apiVersion),
            p.limits.maxImageDimension2D,p.limits.maxComputeWorkGroupInvocations);
    }
    end(inst,NULL);
    return 0;
}
