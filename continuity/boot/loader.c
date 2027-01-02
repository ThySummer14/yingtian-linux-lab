// Small ARM64 EFI application used only in fresh QEMU virt guests.
// UEFI 2.10, sections 4, 7.4, 9 and 10. The EFI stub owns ExitBootServices.
#include <stddef.h>
#include <stdint.h>

typedef uintptr_t status;
typedef void *handle;
typedef struct { uint32_t a; uint16_t b, c; uint8_t d[8]; } guid;
typedef struct { uint64_t magic; uint32_t rev, size, crc, reserved; } header;
struct console {
    void *reset;
    status (*print)(struct console *, const uint16_t *);
};
struct loaded {
    uint32_t revision;
    handle parent;
    void *system;
    handle device;
    void *path, *reserved;
    uint32_t option_bytes;
    const uint16_t *options;
};
struct paths {
    void *size, *duplicate, *append;
    void *(*add_node)(const void *, const void *);
};
struct services {
    header hdr;
    void *first[6];
    status (*free_pool)(void *);
    void *events[9];
    status (*protocol)(handle, const guid *, void **);
    void *misc[5];
    status (*load)(uint8_t, handle, const void *, const void *, size_t, handle *);
    status (*start)(handle, size_t *, void **);
    void *more[13];
    status (*locate)(const guid *, void *, void **);
};
struct runtime {
    header hdr;
    void *functions[10];
    void (*reset)(uint32_t, status, size_t, const void *);
};
struct table {
    header hdr;
    void *vendor;
    uint32_t revision;
    handle input_handle;
    void *input;
    handle output_handle;
    struct console *out;
    void *error_handle, *error;
    struct runtime *runtime;
    struct services *boot;
};
_Static_assert(sizeof(void *) == 8 && sizeof(wchar_t) == 2, "ARM64 EFI only");
_Static_assert(offsetof(struct table, boot) == 96 && offsetof(struct runtime, reset) == 104, "System table ABI");
_Static_assert(offsetof(struct services, protocol) == 152 && offsetof(struct services, load) == 200 &&
               offsetof(struct services, locate) == 320, "Boot services ABI");
_Static_assert(offsetof(struct loaded, options) == 56, "Loaded image ABI");

static const guid image_protocol = {0x5b1b31a1,0x9562,0x11d2,{0x8e,0x3f,0,0xa0,0xc9,0x69,0x72,0x3b}};
static const guid device_path = {0x09576e91,0x6d3f,0x11d2,{0x8e,0x39,0,0xa0,0xc9,0x69,0x72,0x3b}};
static const guid path_utils = {0x0379be4e,0xd706,0x437d,{0xb0,0x37,0xed,0xb8,0x2f,0xb7,0x72,0xa4}};
static const struct {
    uint8_t type, subtype;
    uint16_t length;
    uint16_t name[sizeof(L"\\LINUX.EFI") / 2];
} kernel = {4, 4, sizeof(kernel), L"\\LINUX.EFI"};
static const uint16_t options[] =
    L"console=ttyAMA0 loglevel=6 ylab_disk=1 initrd=\\INIT.GZ"
#ifndef QUERY_CONSOLE
    // Serial output is a pipe, with no terminal on the other end to answer DSR.
    L" systemd.tty.term.console=dumb systemd.tty.rows.console=24 systemd.tty.columns.console=80"
#endif
    ;
#define FAILURE (UINT64_C(1) << 63)

static status stop(struct table *s, const uint16_t *message, status err) {
    s->out->print(s->out, message);
    // End this virtual machine even when the next stage is intentionally absent.
    s->runtime->reset(2, err, 0, NULL);
    return err;
}

status efi_main(handle self, struct table *s) {
    if (!self || !s || s->hdr.magic != UINT64_C(0x5453595320494249) ||
        s->hdr.size < sizeof(*s) || !s->out || !s->out->print ||
        !s->runtime || !s->runtime->reset || !s->boot || s->boot->hdr.size < sizeof(struct services))
        return FAILURE | 2;
    struct services *b = s->boot;
    struct paths *u = NULL;
    struct loaded *parent = NULL, *child = NULL;
    void *disk = NULL;
    handle linux_image = NULL;
    s->out->print(s->out, L"YBOOT EFI entry\r\n");
    if (b->protocol(self, &image_protocol, (void **)&parent) || !parent || !parent->device ||
        b->protocol(parent->device, &device_path, &disk) || !disk ||
        b->locate(&path_utils, NULL, (void **)&u) || !u || !u->add_node)
        return stop(s, L"YBOOT no device path\r\n", FAILURE | 3);

    // Resolve the kernel on this very same volume. No device enumeration or alternate paths.
    void *path = u->add_node(disk, &kernel);
    if (!path) return stop(s, L"YBOOT path allocation failed\r\n", FAILURE | 9);
    status err = b->load(0, self, path, NULL, 0, &linux_image);
    b->free_pool(path);
    if (err == (FAILURE | 14)) return stop(s, L"YBOOT kernel not found\r\n", err);
    if (err || !linux_image) return stop(s, L"YBOOT load failed\r\n", FAILURE | 1);
    if (b->protocol(linux_image, &image_protocol, (void **)&child) || !child ||
        child->device != parent->device || child->parent != self)
        return stop(s, L"YBOOT unexpected volume\r\n", FAILURE | 3);
    child->option_bytes = sizeof(options);
    child->options = options;
    s->out->print(s->out, L"YBOOT EFI same volume\r\n");
    err = b->start(linux_image, NULL, NULL);
    return stop(s, L"YBOOT kernel returned\r\n", err);
}
