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
