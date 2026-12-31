#!/usr/bin/bash
# Detached from physical hardware. Only the device tree and service manager
# are fixtures. Run the actual group management, file install and udev reload.
set -eu -o pipefail
[[ $UID == 0 && $(cat /sys/block/vdb/serial) == lab-input && -e /lab/guest/init ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
[[ $OMARCHY_PATH == /home/lab/omarchy && -f $OMARCHY_PATH/install/hardware/android/xiaomi-yingtian.sh ]]
export OMARCHY_PROC_ROOT=/tmp/simulated-dt/proc OMARCHY_SYS_ROOT=/tmp/simulated-dt/sys
mkdir -p "$OMARCHY_PROC_ROOT/device-tree" "$OMARCHY_SYS_ROOT/firmware"
printf 'xiaomi,xring_o3-q81a-pad\0' > "$OMARCHY_PROC_ROOT/device-tree/compatible"
hw() { setpriv --reuid=65534 --regid=65534 --groups=render,video --no-new-privs "$OMARCHY_PATH/bin/$@"; }
omarchy-hw-aarch64-android() { hw omarchy-hw-aarch64-android; }
omarchy-hw-match-device-tree() { hw omarchy-hw-match-device-tree "$@"; }
systemctl() { printf '%s\n' "$*" >> /out/service-requests.log; }
setup="$OMARCHY_PATH/install/hardware/android/xiaomi-yingtian.sh"
[[ $(hw omarchy-hw-platform) == aarch64-android ]]
if [[ $PHASE == liveold || $PHASE == livenew || $PHASE == isolated || $PHASE == session || $PHASE == resume ]]; then
    # No deferred hardware pass may precede this invocation.
    [[ ! -f /etc/udev/rules.d/90-loa-touchscreen.rules ]]
    if systemd-detect-virt --chroot -q; then exit 1; fi
    export OMARCHY_IMAGE_DEFERRED_HARDWARE=0 OMARCHY_INSTALL_USER=nobody
    if [[ $PHASE == isolated || $PHASE == session || $PHASE == resume ]]; then
        # In this guest only, allocate the targeted group to a separate test
        # identity instead of the desktop user. No host account is involved.
        useradd --system -M -U --shell /usr/bin/nologin labreader
        OMARCHY_INSTALL_USER=labreader
    fi
    source "$setup"
    udevadm verify /etc/udev/rules.d/90-loa-touchscreen.rules
    [[ " $(id -Gn "$OMARCHY_INSTALL_USER") " == *" omarchy-touch "* ]]
    if [[ $PHASE == isolated || $PHASE == session || $PHASE == resume ]]; then
        [[ " $(id -Gn nobody) " != *" omarchy-touch "* ]]
        [[ " $(id -Gn labreader) " != *" input "* ]]
    fi
    [[ " $(id -Gn nobody) " != *" input "* ]]
    if grep -q '^start ' /out/service-requests.log; then exit 1; fi
    exit 0
fi
export OMARCHY_IMAGE_DEFERRED_HARDWARE=1 OMARCHY_INSTALL_USER=""
PROVISIONING_DIR=/var/lib/omarchy/provisioning
mkdir -p "$PROVISIONING_DIR"
echo video > "$PROVISIONING_DIR/groups"
source "$setup"
source "$setup"
[[ -s /etc/udev/rules.d/90-loa-touchscreen.rules ]]
udevadm verify /etc/udev/rules.d/90-loa-touchscreen.rules
sed -n '/^user_groups() {/,/^}/p' "$OMARCHY_PATH/bin/omarchy-provision-owner" > /tmp/owner-groups.sh
source /tmp/owner-groups.sh
want=wheel,video
if [[ $PHASE != baseline ]]; then want+=,omarchy-touch; fi
[[ $(user_groups) == "$want" ]]
[[ $(paste -sd, "$PROVISIONING_DIR/groups") == "${want#wheel,}" ]]
useradd -M -U -G "$(user_groups)" futureowner
export OMARCHY_IMAGE_DEFERRED_HARDWARE=0 OMARCHY_INSTALL_USER=nobody
source "$setup"
id futureowner
id nobody
for u in futureowner nobody; do
    [[ " $(id -Gn "$u") " != *" input "* ]]
    if [[ $PHASE != baseline ]]; then [[ " $(id -Gn "$u") " == *" omarchy-touch "* ]]; fi
done
