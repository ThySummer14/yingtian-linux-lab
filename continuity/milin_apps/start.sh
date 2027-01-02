#!/usr/bin/bash
# Only run as PID 1 in our existing disposable QEMU guest. No host filesystem shares.
set -eu -o pipefail
[[ $$ == 1 && $(stat -f -c %T /) == tmpfs && $(uname -r) == *-yingtian-lab-suspend ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
grep -qw 'phase=shared' /proc/cmdline
[[ $(cat /sys/block/vdb/serial) == lab-input && $(cat /sys/block/vdd/serial) == lab-output ]]
[[ $(cat /sys/block/vdc/serial) == lab-home && $(cat /sys/block/vde/serial) == lab-packages ]]
[[ $(cat /sys/block/vde/ro) == 1 && $(cat /sys/block/vdc/size) == 29360128 ]]
trap 'echo LAB_FAILURE; /lab/busybox poweroff -f' EXIT
export LANG=C.UTF-8 LC_ALL=C.UTF-8 HOME=/tmp
mount -t tmpfs -o mode=1777 tmpfs /tmp
mount -t tmpfs -o mode=755 tmpfs /run
mkdir -p /out /scratch
ldconfig
# vdc is an empty, newly created sparse file.
cmp -n 1048576 /dev/zero /dev/vdc
mkfs.ext4 -q /dev/vdc
mount -o nodev,nosuid /dev/vdc /scratch
install -d -m 755 -o 65534 -g 65534 /scratch/tree
cd /scratch/tree
echo MILIN_UNPACK
# Only the Ubuntu userspace. Skip home directories, installed launchers and system hooks.
setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs \
    tar -xzf - --no-same-owner --no-same-permissions --exclude=usr/local \
    --exclude=etc/ld.so.preload usr etc root/blender-shadow-lab/bin/blender-one \
    root/blender-src/build/bin/5.0 < /dev/vde
[[ -d usr && ! -L usr && -d etc && ! -L etc ]]
mv root/blender-shadow-lab/bin /scratch/tree/custom
mv root/blender-src/build/bin/5.0 /scratch/tree/custom/5.0
ln -s usr/lib lib
ln -s usr/bin bin
mkdir -p proc sys dev/shm run
install -d -m 1777 tmp
mount -t proc -o ro,nosuid,noexec,nodev proc proc
mount -t sysfs -o ro,nosuid,noexec,nodev sysfs sys
mount -t tmpfs -o nodev,nosuid,mode=1777 tmpfs dev/shm
for file in null zero random urandom; do
    touch "dev/$file"
    mount --bind "/dev/$file" "dev/$file"
done
ln -s /proc/self/fd dev/fd
install -d -m 700 -o 65534 -g 65534 tmp/home tmp/runtime tmp/work
# Populate a fixed, root-owned set of lab files inside the guest test root.
for name in app.py art.py scene.py view.py weston.py yingtian.pyz; do
    cat "/lab/guest/$name" > "$name"
done
cd /
echo MILIN_PROBE
setpriv --no-new-privs python3 -I -B -u /lab/guest/probe.py
bash /lab/guest/write-report.sh
trap - EXIT
echo LAB_SUCCESS
sleep 0.15
/lab/busybox poweroff -f
