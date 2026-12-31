#!/usr/bin/bash
# Called as PID 1 only inside a fresh no-network ARM guest.
set -eu -o pipefail
[[ $$ == 1 && -f /lab/guest/clockcheck.py && -x /lab/busybox ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
grep -Eq ' phase=(plain|shared|power)( |$)' /proc/cmdline
[[ $(cat /sys/block/vda/serial) == lab-arch && $(cat /sys/block/vdb/serial) == lab-input ]]
[[ $(cat /sys/block/vdc/serial) == lab-home && $(cat /sys/block/vdd/serial) == lab-output ]]
[[ $(stat -f -c %T /) == tmpfs && $(uname -r) == *-yingtian-lab-suspend ]]
trap 'echo "LAB_FAILURE startup line=$LINENO"; /lab/busybox poweroff -f' EXIT
install -d -m 755 /
mount -t tmpfs -o mode=755 tmpfs /run
mount -t tmpfs -o mode=1777 tmpfs /tmp
mkdir -p /dev/{pts,shm} /var/lib/dbus /run/dbus /source /out
mount -t devpts devpts /dev/pts
mount -t tmpfs -o mode=1777 tmpfs /dev/shm
ln -sfn /proc/self/fd /dev/fd
ln -s /usr/lib/os-release /etc/os-release
export LANG=C.UTF-8 LC_ALL=C.UTF-8 TERM=dumb
for pkg in /lab/mobile/arch_*/*.pkg.tar.xz; do bsdtar -xf "$pkg" -C / usr; done
dbus-uuidgen --ensure=/run/machine-id
ln -sfn /run/machine-id /etc/machine-id
ln -sfn /run/machine-id /var/lib/dbus/machine-id
ldconfig
systemd-sysusers >/out/sysusers.log 2>&1
tar -xzf /lab/omarchy.tar.gz -C /source --strip-components=1
if grep -qw 'phase=power' /proc/cmdline; then
    source /lab/guest/sleep-init.sh
    exit 1
fi
/usr/lib/systemd/systemd-udevd --daemon
udevadm trigger --action=add || :
udevadm settle -t 5
python3 -u /lab/guest/graphics.py >/out/graphics.log 2>&1 || { tail -20 /out/graphics.log; exit 1; }
bash /lab/guest/write-report.sh
trap - EXIT
echo LAB_SUCCESS
/lab/busybox poweroff -f
