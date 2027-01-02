// Only the AIR shader text comes from the original fetch test. Use a separate
// command stream and check all channels independently after each pass.
#[test]
fn lab_pixels() {
    use crate::tests::draw::on_device::{readable, SIDE as WIDTH};
    use crate::{ClearColor, ColorAttachmentDescriptor, FunctionDescriptor, Library,
                LoadAction, RenderPassDescriptor, StageSource, StoreAction};
    use std::sync::atomic::Ordering;

    let air = metal2vulkan_devtools::llvm_assemble_text(include_str!("fetch.air"));
    let lib = Library::from_air(&air).unwrap();
    let vertex = examples();
    let fmt = PixelFormat::RGBA32Uint;
    for (simulate, capped) in [(false, false), (true, false), (true, true)] {
        let options = || crate::DeviceOptions {
            in_place_colors_cap: capped.then_some(4),
            ..Default::default()
        };
        crate::tests::command::on_device::each_device_with(options, |name, _, device| {
            let core = device.core();
            assert_eq!(core.lazily_allocated, 0);
            core.stands.simulate_lazily_allocated.store(simulate, Ordering::Relaxed);
            let caps = &core.capabilities;
            let (feedback, tile) = crate::texture::transient_reads(
                caps.feedback_loop, core.use_inputs(1), core.tile_reads(1));
            let eligible = simulate && (!feedback || tile);
            let queue = device.new_command_queue(4).unwrap();
            device.grant_indices(IndexClass::Texture, 4096, 12).unwrap();
            let out = readable(&device, fmt, 1, 4096);
            let mut buffers = Buffers::new(&device);
            let pos = buffers.of(&device, &floats(&[-1., -1., 3., -1., -1., 3.]));
            let color = buffers.of(&device, &floats(&[0.; 12]));
            let mut index = 4097;
            for slot in [1, 4] {
                let [step, fold] = ["step", "fold"].map(|op| {
                    let function = lib.function(&format!("{op}_c{slot}")).unwrap();
                    let mut d = descriptor(&vertex, "colored_fragment", fmt);
                    d.fragment = Some(StageSource::Function(FunctionDescriptor::new(function)));
                    d.color_attachments[slot] = Some(ColorAttachmentDescriptor::new(fmt));
                    state(name, &device, &d)
                });
                for shader_read in [false, true] {
                    let mut d = TextureDescriptor::new(TextureType::Type2D, fmt, WIDTH, WIDTH);
                    d.storage_mode = StorageMode::Memoryless;
                    d.usage = TextureUsage::RENDER_TARGET;
                    if shader_read { d.usage |= TextureUsage::SHADER_READ; }
                    let image = device.new_texture(&d, Some(index)).unwrap();
                    index += 1;
                    let transient = image.object().image_usage().contains(
                        ash::vk::ImageUsageFlags::TRANSIENT_ATTACHMENT);
                    assert_eq!(transient, eligible);
                    for steps in [1u32, 3, 2] {
                        let mut pass = RenderPassDescriptor::default();
                        let output = &mut pass.color_attachments[0];
                        output.texture = Some(out.clone());
                        output.load_action = LoadAction::Clear;
                        output.clear_color = ClearColor::new(99., 99., 99., 99.);
                        output.store_action = StoreAction::Store;
                        let scratch = &mut pass.color_attachments[slot];
                        scratch.texture = Some(image.clone());
                        scratch.load_action = LoadAction::Clear;
                        scratch.clear_color = ClearColor::new(0., 0., 0., 0.);
                        scratch.store_action = StoreAction::DontCare;
                        let cmd = queue.command_buffer().unwrap();
                        let mut encoder = cmd.render_command_encoder(&pass).unwrap();
                        encoder.set_vertex_buffer(Some(&pos), 0, 0).unwrap();
                        encoder.set_vertex_buffer(Some(&color), 0, 1).unwrap();
                        for pipeline in std::iter::repeat_n(&step, steps as usize).chain([&fold]) {
                            encoder.set_render_pipeline_state(pipeline).unwrap();
                            encoder.draw_primitives(PrimitiveType::Triangle, 0, 3, 1, 0).unwrap();
                        }
                        encoder.end_encoding();
                        drop(pass);
                        ran(name, &cmd);
                        let bytes = read(&out, 16);
                        assert_eq!(bytes.len(), (WIDTH * WIDTH * 16) as usize);
                        let expected = [steps, 2 * steps, 3 * steps, 4 * steps];
                        for texel in bytes.chunks_exact(16) {
                            let pixel = [0, 4, 8, 12].map(|i| u32::from_le_bytes(
                                texel[i..i+4].try_into().unwrap()));
                            assert_eq!(pixel, expected, "slot {slot}, steps {steps}, lazy {simulate}");
                        }
                        let fallback = image.has_transient_fallback();
                        assert_eq!(fallback, transient && slot >= caps.in_place_colors as usize);
                        let hex: String = bytes.iter().map(|b| format!("{b:02x}")).collect();
                        println!("LAB pixels {} {} {slot} {} {steps} {} {} {hex}",
                            u8::from(simulate), u8::from(capped), u8::from(shader_read),
                            u8::from(transient), u8::from(fallback));
                    }
                }
            }
        });
    }
}
