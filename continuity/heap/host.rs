//! Test fixture only. The decision functions and PR tests are included from pinned sources.
#![allow(dead_code, non_camel_case_types)]
use std::{cell::Cell, sync::Mutex};

mod vk {
    #[derive(Clone, Copy)]
    pub struct MemoryRequirements { pub size: u64, pub alignment: u64, pub memory_type_bits: u32 }
    pub enum Result { ERROR_UNKNOWN }
}
mod device {
    pub fn lock<T>(m: &super::Mutex<T>) -> std::sync::MutexGuard<'_, T> { m.lock().unwrap() }
}
#[derive(Clone, Copy, PartialEq)]
enum MemoryClass { Private, Shared }
#[derive(Clone, Copy, PartialEq)]
enum StorageMode { Private, Shared, Memoryless }
#[derive(Clone, Copy, PartialEq)]
enum TextureType { D2, TextureBuffer }
#[derive(Clone, Copy, PartialEq)]
enum PixelFormat { Color, Stencil8 }
#[derive(Clone, Copy, PartialEq)]
struct TextureDescriptor { texture_type: TextureType, storage_mode: StorageMode, pixel_format: PixelFormat }
#[derive(Clone, Copy)]
struct BlockId(u64);
#[derive(Clone, Copy)]
struct HeapRange { block: BlockId, offset: u64, len: u64 }
#[derive(Clone, Copy)]
struct SizeAndAlign { size: u64, align: u64 }
enum Gap { HeapTexture { pixel_format: PixelFormat } }
enum Refusal { HeapTexturePlace { offset: u64, size: u64, align: u64, heap_len: u64 } }
enum Error { Unsupported(Gap), Refused(Refusal), Vulkan { call: &'static str, result: vk::Result } }
struct Memory { class: MemoryClass, len: u64, own: Option<()> }
impl Memory {
    fn base(&self) -> u64 { 0 }
    fn is_exported_dmabuf(&self) -> bool { false }
}
struct Block { memory: Memory }
enum Source<'a> { Heap(Block, HeapRange, u64), HeapOwn(Block, HeapRange), Unused(&'a ()) }

// Only the test inputs stand in for a device, allocator and format lookup.
type Requirements = (vk::MemoryRequirements, bool);
struct MemoryTypes { private: u32, shared: u32 }
struct Core {
    memory_types: MemoryTypes, granularity: u64, atom: u64, unified_memory: bool,
    private_heap_own_fit: Mutex<Vec<(TextureDescriptor, (u64, u64), bool)>>,
    first: Cell<Requirements>, second: Option<Requirements>, calls: Cell<u32>,
}
struct Device { core: Core, class: MemoryClass }
struct Plan(Requirements, Option<Requirements>);
impl Plan {
    fn second_of(&self, _: &TextureDescriptor) -> Option<Self> { self.1.map(|s| Plan(s, None)) }
}
fn plane_read(_: &TextureDescriptor, _: &Plan) -> Result<(), Error> { Ok(()) }
fn image_requirements(core: &Core, _: &TextureDescriptor, _: &(), plan: &Plan) -> Requirements {
    core.calls.set(core.calls.get() + 1);
    plan.0
}
impl Device {
    fn core(&self) -> &Core { &self.core }
    fn prepare(&self, _: &TextureDescriptor) -> Result<((), Plan, ()), Error> {
        Ok(((), Plan(self.core.first.get(), self.core.second), ()))
    }
    fn heap_block(&self, _: BlockId) -> Result<Block, Error> {
        Ok(Block { memory: Memory { class: self.class, len: 8192, own: None } })
    }
    fn heap_texels_fit(&self, _: &TextureDescriptor) -> Result<SizeAndAlign, Error> { unreachable!() }
}

include!("runtime.rs");

fn size(r: Result<SizeAndAlign, Error>) -> String {
    match r {
        Ok(s) => format!("{}/{}", s.size, s.align),
        Err(Error::Unsupported(_)) => "unsupported".into(),
        Err(Error::Vulkan { .. }) => "vulkan_error".into(),
        Err(Error::Refused(_)) => "refused".into(),
    }
}

fn main() {
    let normal = (vk::MemoryRequirements { size: 4096, alignment: 256, memory_type_bits: 4 }, false);
    let disjoint = (vk::MemoryRequirements { memory_type_bits: 2, ..normal.0 }, false);
    let zero = (vk::MemoryRequirements { size: 0, alignment: 0, memory_type_bits: 0 }, false);
    let zero_size = (vk::MemoryRequirements { size: 0, ..normal.0 }, false);
    let empty_mask = (vk::MemoryRequirements { memory_type_bits: 0, ..normal.0 }, false);
    for (name, first, second, offset, class) in [
        ("compatible", normal, None, 0, MemoryClass::Private),
        ("dedicated", (normal.0, true), None, 0, MemoryClass::Private),
        ("disjoint", disjoint, None, 0, MemoryClass::Private),
        ("empty_mask", empty_mask, None, 0, MemoryClass::Private),
        ("zero_then_valid", zero, None, 0, MemoryClass::Private),
        ("zero_size_valid_mask", zero_size, None, 0, MemoryClass::Private),
        ("zero_second_plane", normal, Some(zero), 0, MemoryClass::Private),
        ("two_plane_disjoint", normal, Some(disjoint), 0, MemoryClass::Private),
        ("misaligned", disjoint, None, 1, MemoryClass::Private),
        ("past_end", disjoint, None, 4352, MemoryClass::Private),
        ("shared_excludes_shared", normal, None, 0, MemoryClass::Shared),
    ] {
        let dev = Device { class, core: Core {
            memory_types: MemoryTypes { private: 2, shared: 1 }, granularity: 256, atom: 64,
            unified_memory: true, private_heap_own_fit: Mutex::default(),
            first: Cell::new(first), second, calls: Cell::new(0),
        }};
        let storage_mode = match class {
            MemoryClass::Private => StorageMode::Private,
            MemoryClass::Shared => StorageMode::Shared,
        };
        let desc = TextureDescriptor { texture_type: TextureType::D2, pixel_format: PixelFormat::Color, storage_mode };
        let heap = HeapRange { block: BlockId(1), offset: 0, len: 8192 };
        let strict = size(dev.heap_texture_size_and_align(&desc));
        let query = dev.guest_size(&desc);
        let before = dev.core.calls.get();
        let route = if !query.as_ref().is_ok_and(|s| s.size > 0) {
            "skipped"
        } else {
            match dev.heap_source(&desc, heap, offset) {
                Ok(Source::HeapOwn(..)) => "HeapOwn",
                Ok(Source::Heap(..)) => "Heap",
                Err(Error::Refused(Refusal::HeapTexturePlace { .. })) => "bad_place",
                _ => panic!("unexpected route"),
            }
        };
        let extra = dev.core.calls.get() - before;
        let retry = if name == "zero_then_valid" {
            dev.core.first.set(normal);
            size(dev.guest_size(&desc))
        } else { "-".into() };
        println!("{} {} {} {} {} {}", name, strict, size(query), route, extra, retry);
    }
}
