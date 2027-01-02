// A console-only ARM64 test application for a diskless QEMU virt guest.
// EFI 2.11 sections 4 and 12. No OS loader, hardware access or writes to firmware.
#include <stddef.h>
#include <stdint.h>

struct output {
    void *reset;
    uintptr_t (*print)(struct output *, const uint16_t *);
};

struct table {
    uint8_t guid[16];
    const void *data;
};

struct system_table {
    uint64_t signature;
    uint32_t revision, bytes, crc, reserved;
    const uint16_t *vendor;
    uint32_t firmware_revision;
    void *input_handle, *input, *output_handle;
    struct output *out;
    void *error_handle, *error, *runtime, *boot;
    size_t count;
    const struct table *entries;
};

_Static_assert(sizeof(void *) == 8 && sizeof(wchar_t) == 2, "ARM64 EFI ABI required");
_Static_assert(offsetof(struct system_table, out) == 64, "Unexpected console layout");
_Static_assert(offsetof(struct system_table, entries) == 112, "Unexpected tables layout");
_Static_assert(sizeof(struct table) == 24, "Unexpected table size");

static int contains(const struct system_table *s, const uint8_t *guid) {
    for (size_t i = 0; i < s->count; ++i) {
        const struct table *item = &s->entries[i];
        unsigned k = 0;
        while (k < 16 && item->guid[k] == guid[k]) ++k;
        if (k == 16 && item->data) return 1;
    }
    return 0;
}

// Check only whether the firmware advertises a table. Never follow its payload.
uintptr_t efi_main(void *image, const struct system_table *s) {
    static const uint8_t fdt[16] = {0xd5,0x21,0xb6,0xb1,0x9c,0xf1,0xa5,0x41,
                                    0x83,0x0b,0xd9,0x15,0x2c,0x69,0xaa,0xe0};
    static const uint8_t acpi2[16] = {0x71,0xe8,0x68,0x88,0xf1,0xe4,0xd3,0x11,
                                      0xbc,0x22,0x00,0x80,0xc7,0x3c,0x88,0x81};
    if (!image || !s || s->signature != UINT64_C(0x5453595320494249) ||
        s->bytes < sizeof(*s) || !s->out || !s->out->print ||
        s->count > 4096 || (s->count && !s->entries)) return (UINT64_C(1) << 63) | 2;
    struct output *o = s->out;
    uintptr_t result = o->print(o, L"YLAB ARM64 EFI console ready\r\n");
    if (!result) result = o->print(o, contains(s, fdt) ? L"YLAB FDT yes\r\n" : L"YLAB FDT no\r\n");
    if (!result) result = o->print(o, contains(s, acpi2) ? L"YLAB ACPI2 yes\r\n" : L"YLAB ACPI2 no\r\n");
    if (!result) result = o->print(o, L"YLAB returning to firmware\r\n");
    return result;
}
