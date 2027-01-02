/* Only the two pasted-at-build-time OF functions run. No kernel or hardware access. */
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
struct device { const u32 *of_node; int copied; };
struct platform_device { struct device dev; };
struct arm_smmu_device { u32 features, cell_size; };
struct of_phandle_args { int args_count; u32 args[3]; };

#define ARM_SMMU_FEAT_COHERENCY 1U
#define dev_err(...) ((void)0)
#define smmu_err(...) ((void)0)
#define smmu_debug(...) ((void)0)
#define parse_driver_options(dev) ((void)(dev))
#define of_dma_is_coherent(node) (0)
#define KERNEL_VERSION(x, y, z) (((x) << 16) + ((y) << 8) + (z))
#define LINUX_VERSION_CODE KERNEL_VERSION(6, 18, 71)

static int of_property_read_u32(const u32 *node, const char *name, u32 *value)
{
    if (strcmp(name, "#iommu-cells"))
        return -EINVAL;
    *value = *node;
    return 0;
}

static int iommu_fwspec_add_ids(struct device *dev, const u32 *args, int count)
{
    (void)args;
    dev->copied = count;
    return 0;
}

#include "selected.h"

int main(void)
{
    /* One generic control and the declared Q81A width. No device tree is edited. */
    const u32 widths[] = {1, Q81A_WIDTH};
    for (unsigned int i = 0; i < 2; ++i) {
        struct platform_device pdev = {.dev = {.of_node = &widths[i]}};
        struct arm_smmu_device smmu = {0};
        int rc = arm_smmu_device_dt_probe(&pdev, &smmu);
        if (rc != 0 && rc != -EINVAL)
            return 1;
        if (rc == 0) {
            struct of_phandle_args args = {.args_count = (int)widths[i]};
            if (arm_smmu_of_xlate(&pdev.dev, &args))
                return 2;
        }
        printf("%u %s %d\n", widths[i], rc == 0 ? "ok" : "EINVAL", pdev.dev.copied);
    }
    return 0;
}
