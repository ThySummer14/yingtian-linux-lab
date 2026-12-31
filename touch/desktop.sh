#!/usr/bin/bash
# Test a real compositor and the unmodified gesture entry point as the session user.
set -eu -o pipefail
[[ $UID != 0 && -e /lab/guest/init && -n "$XDG_RUNTIME_DIR" ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
export LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe LP_NUM_THREADS=3
export QT_QPA_PLATFORM=wayland XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=Hyprland
export OMARCHY_TINY=1 HYPRLAND_NO_RT=1 HYPRLAND_NO_SD_NOTIFY=1
export LIBSEAT_BACKEND=seatd XDG_SEAT=seat0
export PATH="$OMARCHY_PATH/bin:$PATH"
mkdir -p "$HOME/.config" "$HOME/.cache/hyprland" "$XDG_RUNTIME_DIR/hypr" "$HOME/.local/state"
cp -R "$OMARCHY_PATH/config/hypr" "$HOME/.config/"
cleanup_test() {
  trap - EXIT
  for pid in "${helper:-}" "${client:-}" "${wm:-}"; do
    [[ -n $pid ]] || continue
    kill "$pid" 2>/dev/null || :
    wait "$pid" || :
  done
}
trap cleanup_test EXIT
results=/out
if [[ $PHASE == session || $PHASE == resume ]]; then
    results="$XDG_RUNTIME_DIR/checks"
    mkdir "$results"
fi
Hyprland --config "$HOME/.config/hypr/hyprland.lua" > "$results"/hypr.log 2>&1 &
wm=$!
for _ in {1..120}; do
    kill -0 "$wm" || { tail -12 "$results"/hypr.log; exit 1; }
    sock=$(find "$XDG_RUNTIME_DIR" -maxdepth 1 -name 'wayland-*' -type s -print -quit)
    [[ -n "$sock" ]] && break
    sleep .1
done
[[ -n ${sock:-} ]] || { tail -12 "$results"/hypr.log; exit 1; }
export WAYLAND_DISPLAY=${sock##*/}
sleep .6
hyprctl -j instances > "$results"/instances.json
export HYPRLAND_INSTANCE_SIGNATURE
HYPRLAND_INSTANCE_SIGNATURE=$(jq -er '.[0].instance' "$results"/instances.json)
hyprctl configerrors >"$results"/configerrors.txt
if grep -q '[^[:space:]]' "$results"/configerrors.txt; then cat "$results"/configerrors.txt; exit 1; fi
hyprctl -j devices > "$results"/hypr-devices.json
hyprctl -j version > "$results"/version.json
foot --title=TouchDemo /usr/bin/sleep 90 > "$results"/foot.log 2>&1 &
client=$!
for _ in {1..70}; do
    wid=$(hyprctl -j clients | jq -r --argjson pid "$client" '.[] | select(.pid == $pid) | .address')
    [[ -n $wid ]] && break
    sleep .1
done
[[ -n $wid ]] || { cat "$results"/foot.log; hyprctl -j clients; exit 1; }
finish_desktop() {
    # A successful swipe does not prove that the compositor can shut down.
    if [[ -n ${helper:-} ]]; then
        kill "$helper"
        wait "$helper" || [[ $? == 143 ]]
        unset helper
    fi
    hyprctl dispatch 'hl.dsp.exit()' > "$results"/exit-command.txt
    for _ in {1..80}; do
        kill -0 "$wm" 2>/dev/null || break
        sleep .05
    done
    if kill -0 "$wm" 2>/dev/null; then echo "Timed out closing the compositor"; exit 1; fi
    status=0
    wait "$wm" || status=$?
    unset wm
    echo "$status" >"$results"/exit-status.txt
    echo "Hyprland exit=$status"
    # Save a nonzero plugin exit for the host to report after running both controls.
    # A completed measurement here is separate from the process exit under test.
    if [[ $PHASE != plugin && $PHASE != unbound ]]; then [[ $status == 0 ]]; fi
}

if [[ $PHASE == session || $PHASE == resume ]]; then
    [[ ! -r $SCREEN_NODE && ! -w $SCREEN_NODE ]]
    printf '%s\n' "$WAYLAND_DISPLAY" "$wid" >"$results/desktop"
    touch "$results/ready"
    for _ in {1..1500}; do
        kill -0 "$wm" "$client"
        [[ -f $results/done ]] && break
        sleep .05
    done
    [[ -f $results/done ]]
    finish_desktop
    exit 0
fi
if [[ $PHASE == isolated ]]; then
    [[ ! -r $SCREEN_NODE && ! -w $SCREEN_NODE ]]
    touch "$XDG_RUNTIME_DIR/split-request"
    for _ in {1..150}; do [[ -f "$XDG_RUNTIME_DIR/split-ready" ]] && break; sleep .05; done
    [[ -f $XDG_RUNTIME_DIR/split-ready ]]
elif [[ $PHASE == plugin || $PHASE == unbound ]]; then
    [[ ! -e /usr/lib/loa/touch-gestures.py && ! -r $SCREEN_NODE && ! -w $SCREEN_NODE ]]
    [[ " $(id -Gn) " != *" omarchy-touch "* && " $(id -Gn) " != *" input "* ]]
    python3 - "$SCREEN_NODE" <<'PYTHON'
import os
import sys
for flags in (os.O_RDONLY, os.O_WRONLY, os.O_RDWR):
    try:
        fd = os.open(sys.argv[1], flags | os.O_NONBLOCK)
    except PermissionError:
        continue
    os.close(fd)
    raise SystemExit("Session unexpectedly opened the raw touch panel")
PYTHON
    printf 'panel_access=denied\nhelper=absent\n' > /out/control.txt
    hyprctl plugin load "$HOME/plugin/build/src/libhyprgrass.so"
    sleep .4
    hyprctl -j plugin list > /out/plugins.json
    jq -e 'map(select(.name == "hyprgrass")) | length == 1' /out/plugins.json
    if [[ $PHASE == plugin ]]; then
        hyprctl eval 'dofile("/lab/guest/bind.lua")'
        python3 /lab/guest/rotate.py --init
        sleep .4
    fi
else
    python3 /usr/lib/loa/touch-gestures.py >/out/helper.log 2>&1 &
    helper=$!
    sleep .6
    kill -0 "$helper" || { cat /out/helper.log; exit 1; }
    if [[ $PHASE == devices || $PHASE == refresh ]]; then
        found=0
        for fd in /proc/"$helper"/fd/*; do
            if [[ $(readlink "$fd") == "$SCREEN_NODE" ]]; then found=1; fi
        done
        [[ $found == 1 ]] || { echo "helper has no touch fd"; exit 1; }
    fi
fi
state() {
    current=$(hyprctl -j activeworkspace | jq -er '.id')
    window=$(hyprctl -j clients | jq -er --arg wid "$wid" '.[] | select(.address == $wid) | .workspace.id')
    echo "$1 $current $window" | tee -a /out/actions.txt
}
state start
[[ $current == 1 && $window == 1 ]]
for task in single pair move switch; do
    touch "$XDG_RUNTIME_DIR/$task"
    for _ in {1..150}; do [[ -f "$XDG_RUNTIME_DIR/$task.done" ]] && break; sleep .05; done
    [[ -f $XDG_RUNTIME_DIR/$task.done ]]
    if [[ -n ${helper:-} ]]; then kill -0 "$helper" || { cat /out/helper.log; exit 1; }; fi
    state "$task"
done
if [[ $PHASE != baseline && $PHASE != unbound ]]; then
    printf '%s\n' 'start 1 1' 'single 1 1' 'pair 1 1' 'move 2 2' 'switch 1 2' >/out/expected.txt
else
    printf '%s\n' 'start 1 1' 'single 1 1' 'pair 1 1' 'move 1 1' 'switch 1 1' >/out/expected.txt
fi
diff -u /out/expected.txt /out/actions.txt
if [[ $PHASE != baseline && $PHASE != unbound ]]; then
    python3 /lab/guest/rotate.py "$wid"
fi
if [[ $PHASE == isolated ]]; then
    touch "$XDG_RUNTIME_DIR/stopped"
    for _ in {1..150}; do [[ -f $XDG_RUNTIME_DIR/stopped.done ]] && break; sleep .05; done
    [[ -f $XDG_RUNTIME_DIR/stopped.done ]]
    state stopped
    [[ $current == 1 && $window == 2 ]]
fi
finish_desktop
