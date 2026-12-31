#!/usr/bin/bash
# Executed only inside the lab VM's tmpfs.
set -euo pipefail
[[ $$ == 1 && -e /lab/busybox && -r /lab/guest/virt.config ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
grep -qw 'phase=compile' /proc/cmdline
[[ $(cat /sys/block/vdc/serial) == lab-home && $(cat /sys/block/vdd/serial) == lab-output ]]
[[ $(cat /sys/block/vdc/size) == 10485760 ]]
trap 'echo LAB_FAILURE; /lab/busybox poweroff -f' EXIT
mount -t tmpfs -o mode=755 tmpfs /run
mount -t tmpfs -o mode=1777 tmpfs /tmp
mkdir -p /dev/pts /dev/shm /build
mount -t devpts devpts /dev/pts
mount -t tmpfs -o mode=1777 tmpfs /dev/shm
ln -sfn /proc/self/fd /dev/fd
export LANG=C.UTF-8 LC_ALL=C.UTF-8 TERM=dumb
for pkg in /lab/deps/*.pkg.tar.xz; do bsdtar -xf "$pkg" -C / usr; done
ldconfig
# The wrapper creates a fresh 5 GiB sparse file using open(...,"xb").
cmp -n 5368709120 /dev/vdc /dev/zero
mkfs.ext4 -q -L KBUILDTEST /dev/vdc
mount -t ext4 -o nodev,nosuid /dev/vdc /build
install -d -o 65534 -g 65534 /build/source /build/home /out
export HOME=/build/home
setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs \
    bash /lab/guest/make.sh
sync
umount /build
tar -C /out -cf - . | dd of=/dev/vdd bs=64K status=none
sync
echo LAB_SUCCESS
/lab/busybox poweroff -f
