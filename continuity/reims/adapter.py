# SPDX-License-Identifier: GPL-3.0-or-later
"""Local build-only edits for one version pair. Never apply to a device or a system image."""

from deploy.common import require


def adapt(original):
    # This fixture addresses only the versioned ARM64 ABI, not the separate iOS profile.
    changes = [
        ("rgfxBlockNextRelease(blocks, &b)", "rgfxBlockNextRelease(blocks, &b, nullptr)"),
        ("RgfxIdGrant g;", "int32_t chunk;"),
        (
            "g = rgfxIdChunkGrant(id_owners, feature_word, cl);",
            "chunk = rgfxIdChunkTake(id_owners, RGFX_RESOURCE_ID_SMALL_CHUNKS, cl);",
        ),
        ("if (g.first < 0)", "if (chunk < 0)"),
        ("grant.chunk = g.chunk;", "grant.chunk = static_cast<uint32_t>(chunk);"),
        ("post(g.type, &grant,", "post(RGFX_CMD_RESOURCE_ID_SMALL_CHUNK, &grant,"),
        ("rgfxIdChunkGive(id_owners, (uint32_t)g.first, g.units);", "id_owners[chunk] = nullptr;"),
        ("out.a[0] = g.firstId;", "out.a[0] = 1 + uint64_t(chunk) * RGFX_RESOURCE_ID_SMALL_CHUNK;"),
        (
            "out.a[1] = (uint64_t)g.units * RGFX_RESOURCE_ID_SMALL_CHUNK;",
            "out.a[1] = RGFX_RESOURCE_ID_SMALL_CHUNK;",
        ),
        ("\tcase kRgfxAccelMethodCpuPats:\n\t\treturn kIOReturnUnsupported;\n", ""),
        ("RGFX_FEATURE_MANAGED_AT_OFFSET | ", ""),
        ("RVG_GUEST_ARCH_ARM64_IOS", "RVG_GUEST_ARCH_ARM64"),
    ]
    for before, after in changes:
        require(original.count(before) == 1, "HXNU adapter does not match the pinned source")
        original = original.replace(before, after)
    return original


# A test-only message on private sockets between two synthetic processes.
# The real guest would have a display pipe and IOSurface IDs of its own.
DISPLAY = """
    case composition_test::panelSelector: {
        if (m.nscalars != 1 || m.out_scalars != 1 || m.a[0] > 4) return kIOReturnBadArgument;
        RgfxPresentSurface present{};
        present.iosurface_id = m.a[0] ? composition_test::surfaceId : 0;
        present.transaction_id = m.a[0];
        RgfxComplete event{};
        uint32_t len = 0;
        auto rc = post_answered(RGFX_CMD_PRESENT_SURFACE, &present, sizeof present,
            RGFX_EVT_COMPLETE, &event, sizeof event, &len, nullptr, &c);
        if (rc != kIOReturnSuccess) return rc;
        if (len != sizeof event || event.header.type != RGFX_EVT_COMPLETE) return kIOReturnBadArgument;
        out.nscalars = 1;
        out.a[0] = event.status;
        if (event.status == RGFX_STATUS_OK) lab_read(dev, unsigned(m.a[0]));
        return kIOReturnSuccess;
    }
"""


def display_adapter(original):
    setup = "RvgStatus st = rvg_graphics_device_create(&cfg, &dev);"
    finish = "rvg_quiesce_for_exit(5000);"
    hook = "case kRgfxAccelMethodDoorbell:"
    include = '#include "reims_vgpu.h"'
    declarations = """
#include "pattern.hpp"
extern void lab_begin(RvgGraphicsDeviceConfig &);
extern void lab_read(RvgGraphicsDevice *, unsigned);
extern void lab_end();
"""
    for before, after in (
        (include, include + declarations),
        (setup, "lab_begin(cfg);\n\t" + setup),
        (finish, finish + "\n\tlab_end();"),
        (hook, DISPLAY + hook),
    ):
        require(original.count(before) == 1, "display adapter does not match the pinned source")
        original = original.replace(before, after)
    return original
