// Compiled only in ephemeral copies. Never broaden the memory types a Vulkan allocation accepts.
use super::*;
use std::sync::atomic::{AtomicBool, Ordering};

fn target(d: &TextureDescriptor) -> bool {
    d.storage_mode == StorageMode::Private && d.pixel_format == PixelFormat::BGRA8Unorm
        && d.width == 128 && d.height == 80
}

pub(super) fn force_own(d: &TextureDescriptor) -> bool {
    target(d) && std::env::var("LAB_CASE").unwrap() == "dedicated"
}

pub(super) fn size(
    core: &Core, d: &TextureDescriptor, raw: vk::MemoryRequirements, dedicated: bool,
) -> (vk::MemoryRequirements, bool) {
    static FIRST: AtomicBool = AtomicBool::new(true);
    if !target(d) { return (raw, dedicated); }
    let private = 1u32 << core.memory_type(MemoryClass::Private);
    let mut answer = raw;
    match std::env::var("LAB_CASE").unwrap().as_str() {
        // An artificial answer to the size/compatibility check only. On a one-type device
        // the substitute bit cannot be used to allocate actual Vulkan memory.
        "disjoint" => answer.memory_type_bits = private.rotate_left(1),
        "zero_retry" if FIRST.swap(false, Ordering::Relaxed) => answer = Default::default(),
        _ => {}
    }
    let own = dedicated || force_own(d);
    println!("LAB query {} {} {} {} {} {} {}", private, raw.memory_type_bits, dedicated as u8,
             answer.memory_type_bits, own as u8, answer.size, answer.alignment);
    (answer, own)
}

pub(super) fn source(d: &TextureDescriptor, picked: &Source<'_>) {
    if target(d) {
        let src = match picked {
            Source::Heap(..) => "Heap",
            Source::HeapOwn(..) => "HeapOwn",
            _ => panic!("unexpected heap path"),
        };
        println!("LAB source {src}");
    }
}

pub(super) fn bound(d: &TextureDescriptor, backing: &Backing, size: u64) {
    if target(d) {
        let kind = match backing {
            Backing::Own(..) => "dedicated",
            Backing::Placed(..) => "pool",
            Backing::InBlock => "in_block",
            _ => panic!("unexpected backing"),
        };
        println!("LAB bound {kind} {size}");
    }
}
