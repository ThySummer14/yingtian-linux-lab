//! UEFI application for the QEMU virt test. Never pass a sample DT to a loader.
const std = @import("std");
const u = std.os.uefi;
const File = u.protocol.File;
const BS = u.tables.BootServices;
const platform = @import("platform.zig");
const probe = @embedFile("probe.efi");
const utf16 = std.unicode.utf8ToUtf16LeStringLiteral;
const id: u.Guid align(8) = .{
    .time_low = 0xb1b621d5,
    .time_mid = 0xf19c,
    .time_high_and_version = 0x41a5,
    .clock_seq_high_and_reserved = 0x83,
    .clock_seq_low = 0x0b,
    .node = .{ 0xd9, 0x15, 0x2c, 0x69, 0xaa, 0xe0 },
};

fn mark(comptime event: []const u8) void {
    const out = u.system_table.con_out orelse return;
    _ = out.outputString(utf16("YLINK " ++ event ++ "\r\n"));
}

fn selected() ?*anyopaque {
    const table = u.system_table;
    var found: ?*anyopaque = null;
    for (table.configuration_table[0..table.number_of_table_entries]) |entry| {
        if (!entry.vendor_guid.eql(id)) continue;
        if (found != null) return null;
        found = entry.vendor_table;
    }
    return found;
}

fn inspect(bs: *BS) bool {
    var child: ?u.Handle = null;
    if (bs.loadImage(false, u.handle, null, probe.ptr, probe.len, &child) != .success) return false;
    return bs.startImage(child orelse return false, null, null) == .success;
}

// Limit the original FDT read to its allocated descriptor, never to an address in a sample.
fn native(bs: *BS, pointer: *anyopaque) ![]const u8 {
    var size: usize = 0;
    var stride: usize = 0;
    var key: usize = 0;
    var version: u32 = 0;
    if (bs.getMemoryMap(&size, null, &key, &stride, &version) != .buffer_too_small)
        return error.BadMap;
    size += 2 * stride; // The map allocation itself may split one descriptor.
    const bytes = try u.pool_allocator.alignedAlloc(u8, 8, size);
    defer u.pool_allocator.free(bytes);
    try bs.getMemoryMap(&size, @ptrCast(bytes.ptr), &key, &stride, &version).err();
    if (stride < @sizeOf(u.tables.MemoryDescriptor) or stride % 8 != 0 or size % stride != 0)
        return error.BadMap;
    var off: usize = 0;
    while (off < size) : (off += stride) {
        const d: *const u.tables.MemoryDescriptor = @ptrCast(@alignCast(bytes[off..].ptr));
        switch (d.type) {
            .loader_data, .boot_services_data, .runtime_services_data, .acpi_reclaim_memory, .acpi_memory_nvs => {},
            else => continue,
        }
        const addr = @intFromPtr(pointer);
        if (d.attribute.rp or addr % 8 != 0 or addr < d.physical_start) continue;
        const length = try std.math.mul(u64, d.number_of_pages, 4096);
        const available = length -| (addr - d.physical_start);
        if (available < 40) continue;
        const buf: [*]const u8 = @ptrCast(pointer);
        const n = try platform.total(buf[0..40]);
        if (n > available) return error.ShortTable;
        return buf[0..n];
    }
    return error.NoTable;
}

fn word(data: []const u8, off: usize) u32 {
    return std.mem.readInt(u32, data[off..][0..4], .big);
}

// The QEMU root must identify itself. A matching byte string in a child is insufficient.
fn virt(dt: []const u8) bool {
    const off = word(dt, 8);
    const names = word(dt, 12);
    if (off +| 8 > names or names > dt.len or word(dt, off) != 1 or dt[off + 4] != 0) return false;
    var pos: usize = off + 8;
    var seen: u2 = 0;
    while (pos + 12 <= names and word(dt, pos) == 3) {
        const n = word(dt, pos + 4);
        const key = names +| word(dt, pos + 8);
        pos += 12;
        if (n > names - pos or key >= dt.len) return false;
        const text = dt[key..];
        const field: u2 = if (std.mem.startsWith(u8, text, "compatible\x00")) 1 else if (std.mem.startsWith(u8, text, "model\x00")) 2 else 0;
        if (field != 0) {
            if (seen & field != 0 or !std.mem.eql(u8, dt[pos..][0..n], "linux,dummy-virt\x00")) return false;
            seen |= field;
        }
        pos = std.mem.alignForward(usize, pos + n, 4);
    }
    return seen == 3;
}

const Original = struct {
    data: []const u8,
    copy: []u8,

    fn check(self: Original) !void {
        if (selected() != @as(*anyopaque, @ptrCast(@constCast(self.data.ptr))) or
            !std.mem.eql(u8, self.copy, self.data)) return error.NotRestored;
    }

    fn sample(self: Original, bs: *BS, root: *const File, comptime name: []const u8, size: usize, fixed: usize) !void {
        var file: *const File = undefined;
        try root.open(&file, utf16(name ++ ".DTB"), File.efi_file_mode_read, 0).err();
        defer _ = file.close();
        const pages = (size + 4095) / 4096;
        var data: [*]align(4096) u8 = undefined;
        try bs.allocatePages(.allocate_any_pages, .acpi_reclaim_memory, pages, &data).err();
        // Keep the pages alive if a configuration entry still refers to them.
        var detached = true;
        defer if (detached) {
            _ = bs.freePages(data, pages);
        };
        var n = size;
        try file.read(&n, data).err();
        if (n != size or try platform.total(data[0..n]) != size) return error.ShortTable;
        const info = try platform.inspect(data[0..n]);
        if (info.bank_count != 3 or !info.gic_match or info.reserved_count != fixed) return error.UnexpectedBoard;

        try self.check();
        mark(name);
        const page: *anyopaque = @ptrCast(data);
        try bs.installConfigurationTable(&id, page).err();
        detached = false;
        // No early return between the two InstallConfigurationTable calls.
        const ran = selected() == page and inspect(bs);
        try bs.installConfigurationTable(&id, @ptrCast(@constCast(self.data.ptr))).err();
        try self.check();
        detached = true;
        if (!ran) return error.Probe;
        mark("restored " ++ name);
    }
};

fn execute(bs: *BS, comptime mismatch: bool) !void {
    const p = selected() orelse return error.NoTable;
    const dt = try native(bs, p);
    if (!virt(dt)) return error.NotVirt;
    const saved = Original{ .data = dt, .copy = try u.pool_allocator.dupe(u8, dt) };
    defer u.pool_allocator.free(saved.copy);
    const parent = try bs.openProtocolSt(u.protocol.LoadedImage, u.handle);
    const disk = parent.device_handle orelse return error.NoDevice;
    const fs = try bs.openProtocolSt(u.protocol.SimpleFileSystem, disk);
    mark("before");
    if (!inspect(bs)) return error.Probe;
    {
        var root: *const File = undefined;
        try fs.openVolume(&root).err();
        defer _ = root.close();
        try saved.sample(bs, root, "OTA", 563855, 31);
        try saved.sample(bs, root, "MICODE", 639566, 30);
    }
    mark("after");
    if (!inspect(bs)) return error.Probe;
    try saved.check();

    const volume = try bs.openProtocolSt(u.protocol.DevicePath, disk);
    const path = try volume.create_file_device_path(u.pool_allocator, utf16("\\YLAB.EFI"));
    defer u.pool_allocator.free(@as([*]u8, @ptrCast(path))[0..path.size()]);
    var loaded: ?u.Handle = null;
    try bs.loadImage(false, u.handle, path, null, 0, &loaded).err();
    const child = loaded orelse return error.NoLoader;
    const app = try bs.openProtocolSt(u.protocol.LoadedImage, child);
    if (app.parent_handle != u.handle or app.device_handle != disk) return error.WrongVolume;
    mark("loader same volume");
    if (mismatch) {
        saved.copy[saved.copy.len - 1] ^= 1; // Negative control. Never touch the live table.
        mark("copy changed");
    }
    try saved.check();
    mark("native identical");
    _ = bs.startImage(child, null, null);
    return error.LoaderReturned;
}

pub fn start(comptime mismatch: bool) u.Status {
    const bs = u.system_table.boot_services orelse return .unsupported;
    execute(bs, mismatch) catch |err| {
        switch (err) {
            error.NotRestored => mark("rejected restoration"),
            error.NoTable => mark("rejected no native table"),
            else => mark("bridge failure"),
        }
        u.system_table.runtime_services.resetSystem(.reset_shutdown, .device_error, 0, null);
    };
    return .device_error;
}

pub fn main() u.Status {
    return start(false);
}
