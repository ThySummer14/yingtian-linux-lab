//! QEMU-only. Temporarily publish sample data to an unmodified EFI diagnostic.
const std = @import("std");
const uefi = std.os.uefi;
const dtb_id: uefi.Guid align(8) = .{
    .time_low = 0xb1b621d5,
    .time_mid = 0xf19c,
    .time_high_and_version = 0x41a5,
    .clock_seq_high_and_reserved = 0x83,
    .clock_seq_low = 0x0b,
    .node = .{ 0xd9, 0x15, 0x2c, 0x69, 0xaa, 0xe0 },
};

fn mark(comptime event: []const u8) void {
    const out = uefi.system_table.con_out orelse return;
    _ = out.outputString(std.unicode.utf8ToUtf16LeStringLiteral("LAB " ++ event ++ "\r\n"));
}

fn dtb() ?*anyopaque {
    const table = uefi.system_table;
    for (table.configuration_table[0..table.number_of_table_entries]) |entry| {
        if (entry.vendor_guid.eql(dtb_id)) return entry.vendor_table;
    }
    return null;
}

const primary = @embedFile("probe.efi");

fn inspect(bs: *uefi.tables.BootServices, binary: []const u8) bool {
    var child: ?uefi.Handle = null;
    if (bs.loadImage(false, uefi.handle, null, binary.ptr, binary.len, &child) != .success) return false;
    return bs.startImage(child orelse return false, null, null) == .success;
}

fn trial(bs: *uefi.tables.BootServices, bytes: []const u8) bool {
    const saved = dtb();
    const count = (bytes.len + 4095) / 4096;
    var memory: [*]align(4096) u8 = undefined;
    if (bs.allocatePages(.allocate_any_pages, .acpi_reclaim_memory, count, &memory) != .success) return false;
    @memcpy(memory[0..bytes.len], bytes);
    const page: *anyopaque = @ptrCast(memory);
    if (bs.installConfigurationTable(&dtb_id, page) != .success) {
        _ = bs.freePages(memory, count);
        return false;
    }
    const ran = dtb() == page and inspect(bs, primary);
    // Do not release memory referenced by the table if restoration fails.
    if (bs.installConfigurationTable(&dtb_id, saved) != .success or dtb() != saved) return false;
    if (bs.freePages(memory, count) != .success or !ran) return false;
    mark("restored");
    return true;
}

pub fn main() uefi.Status {
    const bs = uefi.system_table.boot_services orelse return .unsupported;
    mark("before");
    if (!inspect(bs, primary)) return .device_error;
    mark("sample-pad");
    if (!trial(bs, @embedFile("pad.dtb"))) return .device_error;
    mark("sample-phone");
    if (!trial(bs, @embedFile("phone.dtb"))) return .device_error;
    mark("sample-base");
    if (!trial(bs, @embedFile("base.dtb"))) return .device_error;
    mark("after");
    if (!inspect(bs, primary)) return .device_error;
    mark("embedded-pad");
    if (!inspect(bs, @embedFile("pad.efi"))) return .device_error;
    mark("embedded-phone");
    if (!inspect(bs, @embedFile("phone.efi"))) return .device_error;
    mark("embedded-base");
    if (!inspect(bs, @embedFile("base.efi"))) return .device_error;
    mark("done");
    return .success;
}
