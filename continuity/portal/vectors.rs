//! Synthetic Android-side fixtures, using each revision's real Rust constructors.
#![allow(dead_code)]
mod protocol;
mod stylus;
use protocol::*;
use std::io::{self, Write};

fn emit(data: &[u32]) {
    for value in data {
        io::stdout().write_all(&value.to_le_bytes()).unwrap();
    }
}

fn main() {
    assert!(cfg!(target_endian = "little"));
    emit(&[
        CTRL_MSG_PRODUCER_HELLO, CTRL_MSG_SCREEN_INFO, CTRL_MSG_PICKUP_FDS,
        CTRL_MSG_FDS_READY, HELLO_FD_COUNT as u32, DATA_MSG_BUFS_READY,
        size_of::<ScreenInfo>() as u32, size_of::<BufInfo>() as u32,
    ]);
    for hint in [BUFFER_TRANSFORM_NONE, BUFFER_TRANSFORM_ROT_90,
                 BUFFER_TRANSFORM_ROT_180, BUFFER_TRANSFORM_ROT_270] {
        let pre = pre_rotation(hint);
        let (w, h) = pre_rotated_size(1200, 800, pre);
        emit(&[w, h, display_transform(pre)]);
    }
    let flags = stylus::tool_flags(true, true, false, true, false);
    for event in [
        InputEvent::touch(INPUT_ACTION_DOWN, 300., 500., 7),
        InputEvent::touch(INPUT_ACTION_DOWN, 500., 200., 11),
        InputEvent::touch_frame(),
        InputEvent::touch(INPUT_ACTION_MOVE, 320., 530., 7),
        InputEvent::touch(INPUT_ACTION_UP, 500., 200., 11),
        InputEvent::touch_frame(),
        InputEvent::finger_axis(0, 7.5),
        InputEvent::finger_stop(0),
        InputEvent::tablet_axes(-17., 24., 0.2),
        InputEvent::tablet_tool(300., 500., 0.75, flags),
    ] {
        emit(&[DATA_MSG_INPUT_EVENT, size_of::<InputEvent>() as u32, event.ev_type]);
        io::stdout().write_all(&event.payload).unwrap();
    }
}
