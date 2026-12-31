#!/usr/bin/bash
# Build the pinned Hyprgrass + wf-touch in the guest, under the unprivileged test account.
set -eu -o pipefail
[[ $UID != 0 && -x /lab/busybox && ( $PHASE == plugin || $PHASE == unbound ) ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
cd "$HOME"
mkdir -p plugin
cd plugin
tar -xzf /lab/tools/hyprgrass.tar.gz --strip-components=1
mkdir -p subprojects/wf-touch
tar -xzf /lab/tools/wf-touch.tar.gz --strip-components=1 -C subprojects/wf-touch
# Arch ships GLM's headers and library with CMake metadata only.
# Advertise that same installation to Meson in this one build directory.
test -f /usr/include/glm/glm.hpp && test -f /usr/lib/libglm.a
cat > glm.pc <<'PC'
Name: glm
Description: OpenGL Mathematics
Version: 1.0.3
Cflags: -I/usr/include
Libs: -L/usr/lib -lglm
PC
export PKG_CONFIG_PATH="$PWD"
meson setup build --wrap-mode=nodownload -Dtests=disabled -Dwf-touch:tests=disabled
ninja -C build -j2
test -s build/src/libhyprgrass.so
cat VERSION
echo "Plugin build completed"
