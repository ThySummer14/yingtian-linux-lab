//! The source modules in this directory are supplied transiently by the verifier.
#![allow(dead_code)]
mod protocol;
mod stylus;
use protocol::*;

fn encode(out: &mut [u8; 28], event: InputEvent) {
    out[0..4].copy_from_slice(&DATA_MSG_INPUT_EVENT.to_le_bytes());
    out[4..8].copy_from_slice(&(std::mem::size_of::<InputEvent>() as u32).to_le_bytes());
    out[8..12].copy_from_slice(&event.ev_type.to_le_bytes());
    out[12..].copy_from_slice(&event.payload);
}

#[no_mangle]
pub extern "C" fn pen_packets(
    out: &mut [[u8; 28]; 3], axes: &[f32; 6], time_ms: u32, near: bool,
    tip: bool, eraser: bool, button1: bool, button2: bool,
) {
    let flags = stylus::tool_flags(near, tip, eraser, button1, button2);
    encode(&mut out[0], InputEvent::tablet_axes(axes[3], axes[4], axes[5]));
    encode(&mut out[1], InputEvent::event_time(u64::from(time_ms) * 1_000_000));
    encode(&mut out[2], InputEvent::tablet_tool(axes[0], axes[1], axes[2], flags));
}

#[no_mangle]
pub extern "C" fn finger(out: &mut [u8; 28], action: i32, id: i32, x: f32, y: f32) {
    encode(out, if action == -1 {
        InputEvent::touch_frame()
    } else {
        InputEvent::touch(action, x, y, id)
    });
}

// Negative controls only. These two Portal event numbers overlap Milin pen events.
#[no_mangle]
pub extern "C" fn scroll(out: &mut [u8; 28], axis: u32, stop: bool) {
    encode(out, if stop {
        InputEvent::finger_stop(axis)
    } else {
        InputEvent::finger_axis(axis, 12.75)
    });
}

#[no_mangle]
pub extern "C" fn geometry(out: &mut [u32; 3], width: u32, height: u32, turn: usize) {
    let hint = [BUFFER_TRANSFORM_NONE, BUFFER_TRANSFORM_ROT_90,
        BUFFER_TRANSFORM_ROT_180, BUFFER_TRANSFORM_ROT_270][turn];
    let pre = pre_rotation(hint);
    let (w, h) = pre_rotated_size(width, height, pre);
    *out = [w, h, display_transform(pre)];
}

#[no_mangle]
pub extern "C" fn tilt_reference(out: &mut [f32; 2]) {
    let (x, y) = stylus::tilt_degrees(0.4, 1.2);
    *out = [x, y];
}
