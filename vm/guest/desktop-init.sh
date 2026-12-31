#!/usr/bin/bash
# PID 1 only in our networkless QEMU guest with a memory-backed root.
set -eu -o pipefail
[[ $$ == 1 && -x /lab/busybox && -f /lab/guest/init ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
[[ $(cat /sys/block/vda/serial) == lab-arch && $(cat /sys/block/vdb/serial) == lab-input ]]
[[ $(cat /sys/block/vdc/serial) == lab-home && $(cat /sys/block/vdd/serial) == lab-output ]]
[[ $(stat -f -c %T /) == tmpfs ]]
grep -Eq ' phase=(baseline|devices|refresh|liveold|livenew|isolated|session|resume|bridge|plugin|unbound)( |$)' /proc/cmdline
mkdir -p /out
finish_trial() {
    trap - EXIT
    set +e
    echo "guest return=$1 line=$2"
    if [[ -f /lab/guest/write-report.sh ]]; then
        bash /lab/guest/write-report.sh
    else
        tar -C /out -cf - . | dd of=/dev/vdd bs=64K status=none
    fi
    rc=$?
    sync
    if [[ $1 == 0 && $rc == 0 ]]; then echo LAB_SUCCESS; else echo LAB_FAILURE; fi
    /lab/busybox poweroff -f
}
trap 'finish_trial $? $LINENO' EXIT
mount -t tmpfs -o mode=755 tmpfs /run
mount -t tmpfs -o mode=1777 tmpfs /tmp
mkdir -p /dev/{pts,shm} /var/lib/dbus /run/dbus /home
mount -t devpts devpts /dev/pts
mount -t tmpfs -o mode=1777 tmpfs /dev/shm
ln -sfn /proc/self/fd /dev/fd
for fd in 0 1 2; do
    case $fd in 0) file=stdin ;; 1) file=stdout ;; 2) file=stderr ;; esac
    ln -sfn "/proc/self/fd/$fd" "/dev/$file"
done
export LANG=C.UTF-8 LC_ALL=C.UTF-8 TERM=xterm-256color
phase=$(sed -n 's/.* phase=\([a-z]*\).*/\1/p' /proc/cmdline)
echo "phase=$phase $(uname -rm) VT=$([[ -e /dev/tty0 ]] && echo yes || echo no)"
ln -s /usr/lib/os-release /etc/os-release
for package in /lab/desktop/*.pkg.tar.zst /lab/tools/*.pkg.tar.xz; do
    [[ -f $package ]] || continue
    bsdtar -xf "$package" -C / --exclude='.PKGINFO' --exclude='.BUILDINFO' --exclude='.MTREE' --exclude='.INSTALL'
done
if [[ $phase == resume ]]; then
    for pkg in /lab/mobile/arch_*/*.pkg.tar.xz; do bsdtar -xf "$pkg" -C / usr; done
fi
ldconfig
dbus-uuidgen --ensure=/run/machine-id
ln -sfn /run/machine-id /var/lib/dbus/machine-id
ln -sfn /run/machine-id /etc/machine-id
systemd-sysusers > /out/sysusers.log 2>&1
export HOME=/home/lab XDG_RUNTIME_DIR=/run/lab USER=nobody LOGNAME=nobody
install -d -o "$USER" -g "$USER" -m 700 /home/lab "$XDG_RUNTIME_DIR" /out
export OMARCHY_PATH="$HOME/omarchy" PHASE=$phase
plain() { setpriv --reuid="$USER" --regid="$USER" --groups=render,video --no-new-privs "$@"; }
plain mkdir -p "$OMARCHY_PATH"
plain tar -xzf /lab/omarchy.tar.gz -C "$OMARCHY_PATH" --strip-components=1
cd "$OMARCHY_PATH"
apply_change() {
    plain git apply --check "/lab/$1.patch"
    plain git apply "/lab/$1.patch"
    plain sha256sum --check "/lab/$1.sha256" >"/out/$1.log"
}
case $phase in
    devices|liveold) apply_change 26041 ;;
    refresh|livenew|isolated|session|resume) apply_change 26041; apply_change 26044 ;;
esac
if [[ $phase == plugin || $phase == unbound ]]; then
    plain bash /lab/guest/build.sh >/out/build.log 2>&1 || { tail -18 /out/build.log; exit 1; }
    tail -2 /out/build.log
elif [[ $phase != bridge ]]; then
    plain bash test/shell.d/android-tablet-services-test.sh >/out/tablet.log 2>&1 || {
        tail -15 /out/tablet.log
        exit 1
    }
    ! grep -q '# SKIP' /out/tablet.log || exit 1
fi
systemd-hwdb update --usr
if [[ $phase == session || $phase == resume ]]; then
    xml=/usr/share/wayland-protocols/staging/ext-session-lock/ext-session-lock-v1.xml
    wayland-scanner client-header "$xml" /run/ext-session-lock.h
    wayland-scanner private-code "$xml" /run/ext-session-lock.c
    wayland-scanner client-header /lab/guest/lock-notify.xml /run/lock-notify.h
    wayland-scanner private-code /lab/guest/lock-notify.xml /run/lock-notify.c
    gcc -O2 -Wall -Werror -I/run /lab/guest/lock_fixture.c /run/ext-session-lock.c /run/lock-notify.c \
        -lwayland-client -o /run/lock-fixture
fi
if [[ $phase == resume && -f /lab/guest/combined.py ]]; then
    cd /
    ln -s "$OMARCHY_PATH" /source
    source /lab/guest/sleep-init.sh
    exit 1
fi
/usr/lib/systemd/systemd-udevd --daemon
udevadm trigger --action=add || :
udevadm settle -t 5
if [[ $phase == bridge ]]; then
    xml=/usr/share/wayland-protocols/stable/xdg-shell/xdg-shell.xml
    wayland-scanner client-header "$xml" /run/xdg-shell.h
    wayland-scanner private-code "$xml" /run/xdg-shell.c
    gcc -O2 -Wall -Werror -I/run /lab/guest/window.c /run/xdg-shell.c -lwayland-client -o /run/window
    script=bridge
else
    script=devices
fi
python3 -u "/lab/guest/$script.py" >/out/"$script".log 2>&1 || { tail -22 /out/"$script".log; exit 1; }
tail -15 /out/"$script".log
