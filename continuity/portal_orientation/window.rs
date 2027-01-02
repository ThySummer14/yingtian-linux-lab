// Appended to portal_input/encode.rs in a temporary directory. Only the selected
// geometry functions run. The native Android window records calls instead of drawing.
use std::cell::Cell;
use std::ffi::c_void;
use std::io::Write;
use std::sync::{Arc, Mutex, atomic::{AtomicBool, AtomicU32, AtomicU64, Ordering}};

mod core {
    pub mod config {
        pub const APP_FILES_ROOT: &str = ".";
        pub fn rootfs() -> std::path::PathBuf { "rootfs".into() }
    }
    pub mod distro {
        use std::{fs, path::Path};
        include!("gnome.inc");
    }
}
mod log {
    macro_rules! info { ($($t:tt)*) => { let _ = format_args!($($t)*); } }
    pub(crate) use info;
}

#[derive(Default)]
struct AnwApi {
    hint: Cell<Option<u32>>,
    buffers: Cell<(u32, u32)>,
    query: (u32, u32),
}
impl AnwApi {
    unsafe fn transform_hint(&self, _: *mut c_void) -> Option<u32> { self.hint.get() }
    unsafe fn set_buffers_transform(&self, _: *mut c_void, _: u32) -> i32 { 0 }
}
mod anw {
    use super::{AnwApi, c_void};
    pub const FORMAT_RGBA_8888: i32 = 1;
    pub unsafe fn get_width(_: *mut c_void, api: &AnwApi) -> i32 { api.query.0 as i32 }
    pub unsafe fn get_height(_: *mut c_void, api: &AnwApi) -> i32 { api.query.1 as i32 }
    pub unsafe fn set_buffers_geometry(_: *mut c_void, api: &AnwApi, w: i32, h: i32, _: i32) -> i32 {
        api.buffers.set((w as u32, h as u32));
        0
    }
}
#[derive(Default)]
struct Inner {
    anw: AnwApi,
    buffer_transform: AtomicU32,
    transform_checked_ns: AtomicU64,
    transform_mismatches: AtomicU32,
    rebind_active: AtomicBool,
    ready_surface_gen: Mutex<Option<u64>>,
    surface_gen: Mutex<u64>,
    screen: Mutex<(u32, u32)>,
    rebind_request: Mutex<Option<(u32, u32, u64)>>,
}
fn current_window(_: &Arc<Inner>) -> Option<*mut c_void> { Some(std::ptr::null_mut()) }
type OwnedFd = ();
mod sys {
    use std::io::Write;
    pub fn send_all(_: &(), wire: &[u8]) -> std::io::Result<()> { std::io::stdout().write_all(wire) }
}
include!("consumer.inc");

fn main() {
    let args: Vec<u32> = std::env::args().skip(1).map(|v| v.parse().unwrap()).collect();
    let [w, h, initial_hint, fresh_hint, old_w, old_h, last_turn] = args[..7] else { unreachable!() };
    let anw = AnwApi::default();
    let win = std::ptr::null_mut();
    anw.hint.set(Some(initial_hint));
    LAST_QUARTER_TRANSFORM.store(last_turn, Ordering::Relaxed);
    let previous = (old_w != 0).then_some((old_w, old_h, 0));
    let wanted = wanted_buffer_transform(Some(initial_hint));
    let assumed = set_window_geometry(win, &anw, w, h, previous).unwrap();
    let (bw, bh) = anw.buffers.get();
    anw.hint.set(Some(fresh_hint));
    let settled = if previous.is_some() { fresh_transform(&anw, win, assumed) } else { assumed };
    let display = display_transform(settled);
    print!("{wanted} {assumed} {settled} {bw} {bh} {display}");
    // Probe both values a mock may report, without asserting the device returns either one.
    for query in [(w,h), (bw,bh)] {
        let inner = Arc::new(Inner {
            anw: AnwApi { hint: Cell::new(Some(fresh_hint)), query, ..Default::default() },
            screen: Mutex::new((w,h)),
            buffer_transform: AtomicU32::new(settled),
            ready_surface_gen: Mutex::new(Some(1)),
            surface_gen: Mutex::new(1),
            ..Default::default()
        });
        follow_transform_hint(&inner, 400_000_000);
        assert!(inner.rebind_request.lock().unwrap().is_none());
        follow_transform_hint(&inner, 800_000_000);
        let request = *inner.rebind_request.lock().unwrap();
        let retried = if let Some((rw, rh, generation)) = request {
            assert_eq!((rw, rh, generation), (w, h, 1));
            let updated = set_window_geometry(win, &anw, w, h, Some((w,h,settled))).unwrap();
            fresh_transform(&anw, win, updated)
        } else { settled };
        print!(" {} {retried}", request.is_some() as u8);
    }
    println!();
    send_display_event(&(), INPUT_TYPE_DISPLAY_TRANSFORM, display).unwrap();
    for (n, point) in args[7..].chunks_exact(3).enumerate() {
        let (x, y, buttons) = (point[0] as f32, point[1] as f32, point[2]);
        let axes = [x, y, (n + 1) as f32 / 8.0, -20.0, 30.0, 0.0];
        let mut packets = [[0; 28]; 3];
        pen_packets(&mut packets, &axes, n as u32 + 1, true, true, false,
                    buttons & 8 != 0, buttons & 16 != 0);
        for packet in packets { std::io::stdout().write_all(&packet).unwrap(); }
        let mut touch = [0; 28];
        finger(&mut touch, if n == 0 { 0 } else { 2 }, 7, x, y);
        std::io::stdout().write_all(&touch).unwrap();
    }
}
