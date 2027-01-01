#!/usr/bin/bash
# Only the existing QEMU guest's PID 1 may run this. The guest root is volatile.
set -eu -o pipefail
[[ $$ == 1 && $(stat -f -c %T /) == tmpfs && $(uname -r) == *-yingtian-lab-suspend ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
[[ $(cat /sys/block/vdb/serial) == lab-input && $(cat /sys/block/vdd/serial) == lab-output ]]
trap 'echo LAB_FAILURE; /lab/busybox poweroff -f' EXIT
mount -t tmpfs -o mode=1777 tmpfs /tmp
mount -t tmpfs -o mode=755 tmpfs /run
mkdir -p /out
ln -sfn /proc/self/fd /dev/fd
ln -sfn /proc/self/fd/0 /dev/stdin
ln -sfn /proc/self/fd/1 /dev/stdout
ln -sfn /proc/self/fd/2 /dev/stderr
export LANG=C.UTF-8 LC_ALL=C.UTF-8 HOME=/tmp
ldconfig
if [[ -f /lab/guest/userspace.py ]]; then
    # The launcher created a new, sparse scratch file. Never accept a host path.
    [[ $(cat /sys/block/vdc/serial) == lab-home && $(cat /sys/block/vde/serial) == lab-packages ]]
    [[ $(cat /sys/block/vde/ro) == 1 && $(cat /sys/block/vdc/size) == 29360128 ]]
    cmp -n 1048576 /dev/zero /dev/vdc
    mkfs.ext4 -q /dev/vdc
    mkdir /scratch
    mount -o nodev,nosuid /dev/vdc /scratch
    mkdir /scratch/pool
    tar -xf /dev/vde --no-same-owner -C /scratch/pool
    install -d -m 700 -o 65534 -g 65534 /scratch/tree
fi
setpriv --reuid=65534 --regid=65534 --clear-groups python3 -I -B -u /lab/guest/packages.py >/out/mobile.json
if [[ -f /lab/guest/userspace.py ]]; then
    python3 -I -B /lab/guest/probe.py
    umount /scratch
fi
bash /lab/guest/write-report.sh
trap - EXIT
echo LAB_SUCCESS
# Allow the emulated UART to drain before poweroff.
sleep 0.15
/lab/busybox poweroff -f
