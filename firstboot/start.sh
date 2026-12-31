#!/usr/bin/bash
# Only PID 1 in a disposable, offline guest may prepare these fixtures.
set -euo pipefail
[[ $$ == 1 && -f /lab/guest/result.sh && -x /lab/busybox ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
grep -Eq ' phase=(novt|vt)( |$)' /proc/cmdline
[[ $(cat /sys/block/vda/serial) == lab-arch && $(cat /sys/block/vdb/serial) == lab-input ]]
[[ $(cat /sys/block/vdc/serial) == lab-home && $(cat /sys/block/vdd/serial) == lab-output ]]
[[ $(stat -f -c %T /) == tmpfs ]]
trap 'echo "LAB_FAILURE startup line=$LINENO"; /lab/busybox poweroff -f' EXIT
install -d -m 755 /
mount -t tmpfs -o mode=755 tmpfs /run
mount -t tmpfs -o mode=1777 tmpfs /tmp
mkdir -p /dev/{pts,shm} /var/lib/dbus /run/dbus /out /source /etc/systemd/system
mount -t devpts devpts /dev/pts
mount -t tmpfs -o mode=1777 tmpfs /dev/shm
ln -sfn /proc/self/fd /dev/fd
ln -s /usr/lib/os-release /etc/os-release
export LANG=C.UTF-8 LC_ALL=C.UTF-8 TERM=xterm-256color
for f in /lab/packages/*.pkg.tar.*; do
    bsdtar -xf "$f" -C / --exclude='.PKGINFO' --exclude='.BUILDINFO' --exclude='.MTREE' --exclude='.INSTALL'
done
dbus-uuidgen --ensure=/run/machine-id
ln -sfn /run/machine-id /etc/machine-id
ln -sfn /run/machine-id /var/lib/dbus/machine-id
ldconfig
systemd-sysusers >/out/sysusers.log 2>&1
tar -xzf /lab/omarchy.tar.gz -C /source --strip-components=1
gcc -O2 -Wall -Wextra -Werror /lab/guest/seat.c -lseat -o /run/seat-probe
install -D -m 644 /source/default/android/core/etc/systemd/system/seatd.service.d/vtbound.conf \
    /etc/systemd/system/seatd.service.d/vtbound.conf
# A stub at the greeter entry point only records that it was started.
# There is no login prompt, session launch, autologin or password handling.
install -D -m 755 /lab/guest/marker.sh /usr/share/omarchy/default/splash/greeter
install -d -o greeter -g "$(id -gn greeter)" -m700 /run/probe
for key in reset existing; do
    tree=/tmp/login-$key
    install -d -o 65534 -g 65534 -m 700 "$tree/etc"
    ln -s /etc/passwd "$tree/etc/passwd"
    if [[ $key == reset ]]; then who=--reset; else who=nobody; fi
    setpriv --reuid=65534 --regid=65534 --clear-groups --no-new-privs \
      /source/bin/omarchy-system-login --root "$tree" "$who"
    cp "$tree/etc/greetd/config.toml" "/out/$key.toml"
    grep -qx 'vt = 1' "/out/$key.toml"
    if grep -q 'initial_session' "/out/$key.toml"; then exit 1; fi
done
cd /etc/systemd/system
owner=/source/install/provisioning/omarchy-provision-owner.service
grep -qx 'TTYPath=/dev/tty1' "$owner"
grep -qx 'ExecStart=/usr/bin/omarchy-provision-owner' "$owner"
for key in plain pending wipe; do
    dir="/run/markers/$key"
    mkdir -p "$dir"
    [[ $key == plain ]] || touch "$dir/pending"
    [[ $key != wipe ]] || touch "$dir/wipe-pending"
    sed -e "s|/var/lib/omarchy/provisioning/|$dir/|g" \
        -e '/^\[Unit\]/a DefaultDependencies=no' \
        -e '/^ExecStartPre=/d' \
        -e "s|^ExecStart=.*|ExecStart=/usr/bin/touch $dir/reached|" \
        "$owner" > "lab-$key.service"
done
cat > lab-check.target <<'UNIT'
[Unit]
Description=Isolated VT comparison
DefaultDependencies=no
Wants=lab-plain.service lab-pending.service lab-wipe.service lab-report.service
UNIT
cat > lab-report.service <<'UNIT'
[Unit]
Description=Test the default display and input setup
DefaultDependencies=no
After=lab-plain.service lab-pending.service lab-wipe.service

[Service]
Type=oneshot
ExecStart=/usr/bin/bash /lab/guest/result.sh
StandardOutput=tty
StandardError=tty
TTYPath=/dev/ttyAMA0
UNIT
cd /
exec /usr/lib/systemd/systemd --system --unit=lab-check.target --log-target=console --log-level=notice --show-status=no
