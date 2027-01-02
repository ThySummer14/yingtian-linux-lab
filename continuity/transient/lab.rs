// Included in the runtime's tests::memoryless::on_device module only.
#[test]
fn lab_input_route() {
    use std::sync::atomic::Ordering;
    each_device(|_, _, device| {
        let core = device.core();
        let caps = &core.capabilities;
        core.stands.simulate_lazily_allocated.store(true, Ordering::Relaxed);
        device.grant_indices(IndexClass::Texture, 4096, 10).unwrap();
        let scratch = device.new_texture(&target(StorageMode::Memoryless, 1), Some(4097)).unwrap();
        let transient = scratch.object().image_usage().contains(ash::vk::ImageUsageFlags::TRANSIENT_ATTACHMENT);
        let inputs = core.use_inputs(1);
        let reads = crate::texture::transient_reads(caps.feedback_loop, inputs, core.tile_reads(1));
        println!("LAB route {} {} {} {} {} {}",
            u8::from(caps.feedback_loop), u8::from(caps.tile_image_color_read),
            u8::from(caps.raster_order), u8::from(inputs), u8::from(reads.0), u8::from(transient));
    });
}

#[test]
fn lab_panel_sizes() {
    use crate::{LoadAction, RenderPassDescriptor, StoreAction};
    use std::sync::atomic::Ordering;

    for (width, height) in [(3408, 2272), (2272, 3408), (2560, 1706)] {
        for simulate in [false, true] {
            each_device(|name, _, device| {
                let core = device.core();
                assert_eq!(core.lazily_allocated, 0);
                core.stands.simulate_lazily_allocated.store(simulate, Ordering::Relaxed);
                let pool = &core.pool;
                let _clock = pool.hold_idle_clock();
                let queue = device.new_command_queue(4).unwrap();
                let mut d = target(StorageMode::Memoryless, 1);
                (d.width, d.height) = (width, height);
                let allocations = || device.counters().metrics().texture_allocations.count;
                let before = allocations();
                for _ in 0..30 {
                    let t = device.new_texture_for_views(&d).unwrap();
                    let flag = ash::vk::ImageUsageFlags::TRANSIENT_ATTACHMENT;
                    assert_eq!(t.object().image_usage().contains(flag), simulate);
                    #[cfg(lab_pool)]
                    assert_eq!(t.transient_memory().is_some(), simulate);
                    let mut pass = RenderPassDescriptor::default();
                    pass.color_attachments[0].texture = Some(t);
                    pass.color_attachments[0].load_action = LoadAction::Clear;
                    pass.color_attachments[0].store_action = StoreAction::DontCare;
                    let cmd = queue.command_buffer().unwrap();
                    cmd.render_command_encoder(&pass).unwrap().end_encoding();
                    drop(pass);
                    ran(name, &cmd);
                    drop(cmd);
                    #[cfg(lab_pool)]
                    if simulate {
                        within("one released transient", || pool.kept_transients() == 1);
                    } else {
                        assert_eq!(pool.kept_transients(), 0);
                    }
                }
                println!("LAB panel {width} {height} {} 30 {}", u8::from(simulate), allocations() - before);
            });
        }
    }
}

#[cfg(lab_pool)]
#[test]
fn lab_pool_lifetime() {
    use std::sync::atomic::Ordering;
    each_device(|_, _, device| {
        let core = device.core();
        assert_eq!(core.lazily_allocated, 0);
        core.stands.simulate_lazily_allocated.store(true, Ordering::Relaxed);
        let pool = &core.pool;
        let clock = pool.hold_idle_clock();
        let d = target(StorageMode::Memoryless, 1);
        let make = || device.new_texture_for_views(&d).unwrap();
        // Live images must have distinct memory, even when more than 32 are live.
        let textures: Vec<_> = (0..33).map(|_| make()).collect();
        let handles: std::collections::HashSet<_> =
            textures.iter().map(|t| t.transient_memory().unwrap()).collect();
        assert_eq!(handles.len(), 33);
        assert_eq!(pool.kept_transients(), 0);
        for (i, texture) in textures.into_iter().enumerate() {
            drop(texture);
            within("a release", || core.reaper.idle());
            assert_eq!(pool.kept_transients(), (i + 1).min(32));
        }
        let peak = pool.kept_transients();
        assert_eq!(peak, 32);
        clock.advance(249_999_999);
        let before = pool.kept_transients();
        clock.advance(1);
        let due = pool.kept_transients();
        assert_eq!((before, due), (32, 0));
        println!("LAB lifetime {} {peak} {before} {due}", handles.len());
    });
}
