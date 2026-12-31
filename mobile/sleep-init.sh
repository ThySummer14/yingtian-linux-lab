#!/usr/bin/bash
# Source only from the power guest's PID 1. Device paths below refer to fixtures.
set -eu -o pipefail
[[ $$ == 1 && $(stat -f -c %T /) == tmpfs && $(cat /sys/block/vdb/serial) == lab-input ]]
grep -Eq ' phase=(power|resume)( |$)' /proc/cmdline
grep -qw 'yingtian_lab=1' /proc/cmdline
[[ $(uname -r) == *-yingtian-lab-suspend && $(cat /sys/block/vdd/serial) == lab-output ]]
board=/source/default/android/xiaomi-yingtian
soc=/source/default/android/xring-o3
fixture=/run/model
mkdir -p "$fixture"/{panel,wlan0,bin} /usr/lib/loa /usr/lib/systemd/system-sleep \
    /etc/systemd/system /etc/systemd/logind.conf.d /run/user
if [[ -f /lab/guest/combined.py ]]; then
    ln -s /run/lab /run/user/65534
    ln -s /sys/class/drm/card0-Virtual-1/dpms "$fixture/dpms"
else
    mkdir -p /run/user/65534/hypr/fixture
    touch /run/user/65534/hypr/fixture/.socket.sock
fi
install -m 644 "$board"/etc/systemd/logind.conf.d/99-yingtian-lid.conf /etc/systemd/logind.conf.d/
# Keep the upstream D-Bus code. Substitute only the missing DSI panel path.
sed 's|/sys/class/drm/card0-DSI-1/dpms|/run/model/dpms|g' \
    "$soc/usr/lib/loa/power-sleep.py" >/usr/lib/loa/power-sleep.py
install -m 644 "$soc/etc/systemd/system/loa-power-sleep.service" /etc/systemd/system/
mkdir -p /etc/systemd/system/loa-power-sleep.service.d
cat > /etc/systemd/system/loa-power-sleep.service.d/lab.conf <<'EOF'
[Service]
Environment=PATH=/run/model/bin:/usr/bin
EOF
# The combined guest forwards display requests to the real virtual desktop.
cat > "$fixture/bin/hyprctl" <<'EOF'
#!/usr/bin/bash
set -eu
[[ $1 == dispatch ]]
case $2 in
    'hl.dsp.dpms({ action = "off" })') value=Off ;;
    'hl.dsp.dpms({ action = "on" })') value=On ;;
    *) exit 3 ;;
esac
if [[ -f /lab/guest/combined.py ]]; then
    /usr/bin/hyprctl "$@" >>/run/model/dispatch.log 2>&1
else
    [[ $HYPRLAND_INSTANCE_SIGNATURE == fixture ]]
    echo "$value" > /run/model/dpms
fi
echo "$value" >> /run/model/display-events
EOF
cat > "$fixture/bin/iw" <<'EOF'
#!/usr/bin/bash
[[ $* == 'dev wlan0 disconnect' ]] || exit 3
echo disconnect >> /run/model/wifi-events
echo down > /run/model/wlan0/operstate
EOF
cat > /usr/lib/loa/power-profile.sh <<'EOF'
#!/usr/bin/bash
[[ $* == 'apply' ]] || exit 3
echo apply >> /run/model/profile-events
EOF
chmod 755 "$fixture/bin/"* /usr/lib/loa/power-profile.sh
for name in thp-wake.sh thp-sleep.sh; do
    sed 's|/sys/kernel/debug/tp_debug/switch_state|/run/model/switch_state|g' \
        "$board/usr/lib/loa/$name" >"/usr/lib/loa/$name"
    chmod 755 "/usr/lib/loa/$name"
done
sed 's|/sys/class/backlight/panel0-backlight|/run/model/panel|g' \
    "$board/usr/lib/systemd/system-sleep/loa-sleep.sh" > "$fixture/panel-hook"
sed 's|/sys/class/net/wlan0|/run/model/wlan0|g' \
    "$soc/usr/lib/systemd/system-sleep/xring-sleep.sh" > "$fixture/radio-hook"
# systemd runs these in parallel with user.slice frozen. Keep distinct logs.
for role in panel radio; do
    hook="/usr/lib/systemd/system-sleep/$role"
    cat > "$hook" <<'EOF'
#!/usr/bin/bash
set -eu
export PATH=/run/model/bin:/usr/bin
cd /run/model
role=${0##*/}
rc=0
bash "./$role-hook" "$@" 2>>"$role-errors" || rc=$?
printf '%s %s %s %s %s\n' "$1" "$2" "$(cat /sys/fs/cgroup/user.slice/cgroup.freeze)" \
    "$(cat dpms)" "$rc" >>"$role-events"
if [[ $role == panel ]]; then
    awk '$1 == "frozen" {print $2}' /sys/fs/cgroup/user.slice/cgroup.events >>frozen-events
    if [[ -f switch_state ]]; then cat switch_state >>touch-events; fi
    # Model a controller losing brightness after the pre hook saved it.
    if [[ $1 == pre ]]; then
        cat /run/loa-sleep-brightness > saved
        echo 0 > panel/brightness
    fi
fi
exit "$rc"
EOF
    chmod 755 "$hook"
done
cat >/etc/systemd/system/lab.service <<'EOF'
[Unit]
DefaultDependencies=no
Wants=dbus.service systemd-logind.service loa-power-sleep.service
After=dbus.service systemd-logind.service loa-power-sleep.service
[Service]
Type=oneshot
ExecStart=/usr/bin/bash /run/run-power
StandardOutput=tty
StandardError=tty
TTYPath=/dev/ttyAMA0
Environment=SYSTEMD_COLORS=0 SYSTEMD_PAGER=cat TERM=dumb
EOF
cat >/run/run-power <<'EOF'
#!/usr/bin/bash
set -eu -o pipefail
[[ $(cat /sys/block/vdb/serial) == lab-input && $(cat /proc/1/comm) == systemd ]]
trap 'tail -15 /out/power.log; journalctl --no-pager -n 14 --no-hostname; echo LAB_FAILURE; /lab/busybox poweroff -f' EXIT
if [[ -f /lab/guest/combined.py ]]; then
    export OMARCHY_PATH=/home/lab/omarchy PHASE=resume SEATD_VTBOUND=0
    systemctl start systemd-udevd.service
    udevadm trigger --action=add || :
    udevadm settle -t 5
    seatd -g seat >/out/seat.log 2>&1 &
    systemd-run --quiet --scope --unit=lab-ui --slice=user.slice \
        python3 -u /lab/guest/combined.py >/out/power.log 2>&1
else
    python3 -u /lab/guest/sleep_trial.py >/out/power.log 2>&1
fi
bash /lab/guest/write-report.sh
trap - EXIT
echo LAB_SUCCESS
/lab/busybox poweroff -f
EOF
exec /usr/lib/systemd/systemd --system --unit=lab.service --log-target=console --log-level=warning --show-status=no
