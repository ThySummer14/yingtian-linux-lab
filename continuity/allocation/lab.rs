// The build script substitutes the guest's size method and labels each independent build.
use ash::vk;
use metal2vulkan::metal::BlendFactor;
use metal2vulkan_runtime::*;
use sha2::{Digest, Sha256};
use std::{path::Path, time::Duration};

const W: u32 = 128;
const H: u32 = 80;
const ROW: u64 = (4 * W) as u64;
const BYTES: u64 = ROW * H as u64;
const WHOLE: Region = Region { origin: [0, 0, 0], size: [W, H, 1] };

fn submit(cb: CommandBuffer) {
    cb.commit().unwrap();
    cb.wait_until_completed().unwrap();
    assert_eq!(cb.status(), CommandBufferStatus::Completed, "{:?}", cb.error());
}

fn blit(q: &CommandQueue, src: &Texture, dst: &Texture) {
    let cb = q.command_buffer().unwrap();
    let mut enc = cb.blit_command_encoder().unwrap();
    enc.copy_from_texture_to_texture(src, dst).unwrap();
    enc.end_encoding();
    submit(cb);
}

fn clear(q: &CommandQueue, tex: &Texture) {
    let mut pass = RenderPassDescriptor::default();
    let color = &mut pass.color_attachments[0];
    color.texture = Some(tex.clone());
    color.load_action = LoadAction::Clear;
    color.store_action = StoreAction::Store;
    color.clear_color = ClearColor::new(64. / 255., 96. / 255., 16. / 255., 128. / 255.);
    let cb = q.command_buffer().unwrap();
    cb.render_command_encoder(&pass).unwrap().end_encoding();
    submit(cb);
}

// Premultiplied BGRA test card. A 4x4 grid gives both fully and partially covered corners.
fn card(cx: i32, color: [u8; 3]) -> Vec<u8> {
    let mut bytes = Vec::with_capacity(BYTES as usize);
    for y in 0..H as i32 {
        for x in 0..W as i32 {
            let mut hits = 0;
            for dy in [1, 3, 5, 7] {
                for dx in [1, 3, 5, 7] {
                    let u = (((x - cx) * 8 + dx).abs() - 24 * 8).max(0);
                    let v = (((y - 40) * 8 + dy).abs() - 13 * 8).max(0);
                    hits += i32::from(u * u + v * v <= (14 * 8i32).pow(2));
                }
            }
            for c in [color[0], color[1], color[2], 255] {
                bytes.push(((hits * i32::from(c) + 8) / 16) as u8);
            }
        }
    }
    bytes
}

fn upload(t: &Texture, bytes: &[u8]) {
    t.replace_region(WHOLE, 0, 0, bytes.into(), ROW, BYTES).unwrap();
}

fn check(name: &str, q: &CommandQueue, private: &Texture, out: &Texture, expected: &[u8]) {
    // Poison the destination before every read. Reusing the prior readback must fail.
    upload(out, &vec![0x55; BYTES as usize]);
    blit(q, private, out);
    read(name, out, expected);
}

fn read(name: &str, out: &Texture, expected: &[u8]) {
    let mut got = vec![0xAA; BYTES as usize];
    out.get_bytes(&mut got, ROW, BYTES, WHOLE, 0, 0).unwrap();
    let mut bad = [0usize; 2];
    let mut alpha = [0usize; 3];
    for (pixel, want) in got.chunks_exact(4).zip(expected.chunks_exact(4)) {
        bad[0] += usize::from(pixel[..3] != want[..3]);
        bad[1] += usize::from(pixel[3] != want[3]);
        alpha[match pixel[3] { 0 => 0, 255 => 2, _ => 1 }] += 1;
    }
    let sha: String = Sha256::digest(&got).iter().map(|b| format!("{b:02x}")).collect();
    println!("LAB pixels {} {} {} {} {} {} {sha}", name, bad[0], bad[1], alpha[0], alpha[1], alpha[2]);
    assert_eq!(got.len(), expected.len());
    assert_eq!(bad, [0, 0]);
}

fn pipeline(device: &Device, blend: bool) -> RenderPipelineState {
    let air = std::fs::read(std::env::args().nth(2).unwrap()).unwrap();
    let lib = Library::from_air(&air).unwrap();
    let function = |name| StageSource::Function(FunctionDescriptor::new(lib.function(name).unwrap()));
    let mut d = RenderPipelineDescriptor::new(function("cover"));
    d.fragment = Some(function("overlay"));
    let mut attachment = ColorAttachmentDescriptor::new(PixelFormat::BGRA8Unorm);
    attachment.blending_enabled = blend;
    attachment.destination_rgb_blend_factor = BlendFactor::OneMinusSourceAlpha;
    attachment.destination_alpha_blend_factor = BlendFactor::OneMinusSourceAlpha;
    d.color_attachments[0] = Some(attachment);
    device.new_render_pipeline_state(&d, |samplers| {
        assert!(matches!(samplers, [NumberedSampler::Read]));
        Ok(vec![0])
    }).unwrap()
}

fn composite(
    name: &str, q: &CommandQueue, pipeline: &RenderPipelineState,
    layer: &Texture, dst: &Texture, bytes: &[u8], white: bool,
) {
    let value = if white { 255 } else { 0 };
    upload(dst, &[value, value, value, 255].repeat((W * H) as usize));
    let mut pass = RenderPassDescriptor::default();
    let color = &mut pass.color_attachments[0];
    color.texture = Some(dst.clone());
    color.load_action = LoadAction::Load;
    color.store_action = StoreAction::Store;
    let cb = q.command_buffer().unwrap();
    let mut enc = cb.render_command_encoder(&pass).unwrap();
    enc.set_render_pipeline_state(pipeline).unwrap();
    enc.set_fragment_texture(Some(layer), 0).unwrap();
    enc.draw_primitives(PrimitiveType::Triangle, 0, 3, 1, 0).unwrap();
    enc.end_encoding();
    submit(cb);
    let mut expected = bytes.to_vec();
    for px in expected.chunks_exact_mut(4) {
        let residual = if white { 255 - px[3] } else { 0 };
        for c in &mut px[..3] { *c += residual; }
        px[3] = 255;
    }
    if name == "control_no_blend" {
        // Actual disabled-blend draw. Count differences from the normal white composite.
        read(name, dst, bytes);
        let (mut color, mut alpha) = (0, 0);
        for (bad, good) in bytes.chunks_exact(4).zip(expected.chunks_exact(4)) {
            color += i32::from(bad[..3] != good[..3]);
            alpha += i32::from(bad[3] != good[3]);
        }
        println!("LAB control {color} {alpha}");
        assert!(color > 0 && alpha > 0);
    } else {
        read(name, dst, &expected);
    }
}

fn size_status(result: Result<SizeAndAlign, Error>) -> &'static str {
    match result {
        Ok(_) => "ok",
        Err(Error::Unsupported(Gap::HeapTexture { .. })) => "unsupported",
        Err(Error::Vulkan { .. }) => "vulkan_error",
        Err(e) => panic!("unexpected size failure: {e}"),
    }
}

fn experiment(device: Device, case: &str) {
    let mut d = TextureDescriptor::new(TextureType::Type2D, PixelFormat::BGRA8Unorm, W, H);
    d.usage = TextureUsage::RENDER_TARGET | TextureUsage::SHADER_READ;
    d.storage_mode = StorageMode::Private;
    if case == "zero_retry" {
        println!("LAB first {}", size_status(device.DEVICE_QUERY(&d)));
    }
    let strict = size_status(device.heap_texture_size_and_align(&d));
    let fit = match device.DEVICE_QUERY(&d) {
        Ok(fit) => fit,
        Err(e) => {
            println!("LAB fit {strict} {} 0 0", size_status(Err(e)));
            return;
        }
    };
    println!("LAB fit {strict} ok {} {}", fit.size, fit.align);
    assert!(fit.size >= BYTES && fit.align > 1);
    let stride = fit.size.next_multiple_of(fit.align);
    let block = device.take_block(MemoryClass::Private, stride * 2).unwrap();
    let heap = HeapRange { block: block.id, offset: 0, len: stride * 2 };
    assert!(block.len >= heap.len);
    device.grant_indices(IndexClass::Texture, 4096, 8).unwrap();
    let make = |offset, index| device.new_heap_texture(&d, Some(index), heap, offset);
    for (label, offset) in [("unaligned", 1), ("past_end", heap.len)] {
        assert!(matches!(make(offset, 4100), Err(Error::Refused(Refusal::HeapTexturePlace { .. }))));
        println!("LAB reject {label}");
    }
    let counters = device.counters();
    let before = counters.gauges();
    let a = make(0, 4096).unwrap();
    let b = make(stride, 4097).unwrap();
    let live = counters.gauges();
    println!("LAB memory {} {} {} {} {}", block.len,
             live.texture_own_bytes - before.texture_own_bytes,
             live.texture_block_held_bytes - before.texture_block_held_bytes,
             live.texture_block_bytes - before.texture_block_bytes,
             live.allocations_in_use - before.allocations_in_use);
    let state = pipeline(&device, true);
    let mut staging = d;
    staging.storage_mode = StorageMode::Shared;
    let src = device.new_texture_for_views(&staging).unwrap();
    let out = device.new_texture_for_views(&staging).unwrap();
    let q = device.new_command_queue(4).unwrap();
    clear(&q, &a);
    check("clear", &q, &a, &out, &[16, 96, 64, 128].repeat((W * H) as usize));
    let old = card(46, [51, 177, 242]);
    let moved = card(82, [210, 83, 77]);
    upload(&src, &old);
    blit(&q, &src, &a);
    blit(&q, &a, &b);
    check("first", &q, &a, &out, &old);
    composite("first_white", &q, &state, &a, &out, &old, true);
    upload(&src, &moved);
    blit(&q, &src, &a);
    check("moved", &q, &a, &out, &moved);
    composite("moved_black", &q, &state, &a, &out, &moved, false);
    check("held", &q, &b, &out, &old);
    composite("held_white", &q, &state, &b, &out, &old, true);
    drop(a);
    let replacement = make(0, 4098).unwrap();
    clear(&q, &replacement);
    check("replacement", &q, &replacement, &out, &[16, 96, 64, 128].repeat((W * H) as usize));
    check("held_again", &q, &b, &out, &old);
    composite("held_black", &q, &state, &b, &out, &old, false);
    println!("LAB transfer {}", counters.metrics().bytes_copied);
    let control = pipeline(&device, false);
    composite("control_no_blend", &q, &control, &b, &out, &old, true);
    drop((replacement, b, src, out, q, state, control));
    assert!(device.wait_idle(Duration::from_secs(10)).unwrap());
    let still_held = || {
        let g = counters.gauges();
        [g.texture_own_bytes, g.texture_block_held_bytes, g.texture_block_bytes]
    };
    let mut pending = still_held();
    println!("LAB released {} {} {}", pending[0], pending[1], pending[2]);
    // The resource reaper can lag behind wait_idle. Bound observation separately from teardown.
    let deadline = std::time::Instant::now() + Duration::from_secs(1);
    while pending != [0, 0, 0] && std::time::Instant::now() < deadline {
        std::thread::sleep(Duration::from_millis(2));
        pending = still_held();
    }
    println!("LAB settled {} {} {}", pending[0], pending[1], pending[2]);
}

fn main() {
    let loader = std::env::args().nth(1).unwrap();
    let case = std::env::var("LAB_CASE").unwrap();
    // SAFETY: use the local Vulkan SDK loader explicitly provided for this experiment.
    let instance = unsafe { Instance::with_drivers(Some(Path::new(&loader)), &[], &[]) }.unwrap();
    let devices = instance.physical_devices().unwrap();
    assert_eq!(devices.len(), 1);
    let p = &devices[0];
    let vk = instance.raw().1;
    // SAFETY: all queried handles belong to this live Vulkan instance.
    let props = unsafe { vk.get_physical_device_properties(p.raw()) };
    assert!(props.device_type == vk::PhysicalDeviceType::CPU);
    assert!(props.device_name_as_c_str().unwrap().to_bytes().starts_with(b"llvmpipe"));
    let n = unsafe { vk.get_physical_device_tool_properties_len(p.raw()) }.unwrap();
    let mut tools = vec![vk::PhysicalDeviceToolProperties::default(); n];
    unsafe { vk.get_physical_device_tool_properties(p.raw(), &mut tools) }.unwrap();
    let validated = tools.iter().any(|t| t.purposes.contains(vk::ToolPurposeFlags::VALIDATION));
    println!("LAB device LAB_REV {case} llvmpipe {} {}", props.api_version, validated as u8);
    let device = Device::new(p, DeviceOptions::default()).unwrap();
    let counts = device.counters();
    experiment(device, &case);
    drop(devices);
    assert!(instance.wait_until_devices_torn_down(Duration::from_secs(10)));
    let end = counts.gauges();
    println!("LAB teardown {} {} {} {} {}", end.textures, end.texture_own_bytes,
             end.texture_block_held_bytes, end.texture_block_bytes, end.blocks);
    println!("LAB done");
}
