//! Only the saved comparison copy changes. The original DT remains intact.
pub fn main() @import("std").os.uefi.Status {
    return @import("bridge.zig").start(true);
}
