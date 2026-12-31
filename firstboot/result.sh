#!/usr/bin/bash
set -euo pipefail
[[ $PPID == 1 && -r /lab/guest/start.sh && $(cat /sys/block/vdd/serial) == lab-output ]]
grep -qw yingtian_lab=1 /proc/cmdline
finish() {
    trap - EXIT
    set +e
    echo "RESULT code=$1 line=$2"
    tar -C /out -cf - . | dd of=/dev/vdd bs=64K status=none
    archived=$?
    sync
    if [[ $1 == 0 && $archived == 0 ]]; then echo LAB_SUCCESS; else echo LAB_FAILURE; fi
    /lab/busybox poweroff -f
}
trap 'finish $? $LINENO' EXIT
export LANG=C.UTF-8 LC_ALL=C.UTF-8
uname -r >/out/release
if [[ -c /dev/tty1 ]]; then echo yes; else echo no; fi > /out/tty1
for key in plain pending wipe; do
    systemctl show "lab-$key.service" -p Result -p ActiveState -p SubState -p ConditionResult \
        -p ExecMainStatus -p StandardInput -p StandardOutput -p TTYPath > "/out/$key.txt"
    reached=no
    [[ ! -f /run/markers/$key/reached ]] || reached=yes
    echo "Reached=$reached" >> "/out/$key.txt"
    echo "CHECK $key $reached $(grep ExecMainStatus "/out/$key.txt")"
done
greetd --help > /out/greetd-help.txt 2>&1 || :
kmscon --help >/out/kmscon-help.txt 2>&1 || :
for key in reset existing; do
    if [[ -f /run/probe/reached ]]; then mv /run/probe/reached "/out/previous-$key"; fi
    rc=0
    timeout -k 1 3 greetd --config "/out/$key.toml" >/out/"$key".log 2>&1 || rc=$?
    echo "status=$rc" > "/out/greetd-$key.txt"
    if [[ -f /run/probe/reached ]]; then
        cat /run/probe/reached >> "/out/greetd-$key.txt"
        echo reached=yes >> "/out/greetd-$key.txt"
    else
        echo reached=no >> "/out/greetd-$key.txt"
    fi
    echo "GREETD $key $rc $(tail -1 /out/greetd-$key.txt)"
    tail -3 "/out/$key.log"
done
systemctl is-enabled seatd.service > /out/seat-enabled.txt 2>&1 || :
systemctl show seatd.service -p ExecStart -p Environment > /out/seat-command.txt
grep -qx 'ExecStart=seatd -g seat' /usr/lib/systemd/system/seatd.service
grep -q SEATD_VTBOUND=0 /out/seat-command.txt
# Only the shipped launch command and its environment are tested here.
SEATD_VTBOUND=0 seatd -g seat > /out/seatd.log 2>&1 &
seat_pid=$!
for _ in {1..80}; do [[ -S /run/seatd.sock ]] && break; sleep .025; done
stat -c '%U:%G %a' /run/seatd.sock | tee /out/socket.txt
for role in video member; do
    groups=render,video
    [[ $role != member ]] || groups+=,seat
    rc=0
    LIBSEAT_BACKEND=seatd timeout -k 1 3 setpriv --reuid=65534 --regid=65534 \
        --groups="$groups" --no-new-privs /run/seat-probe >/out/"$role".txt 2>/out/"$role".log || rc=$?
    echo "status=$rc" >>/out/"$role".txt
    echo "SEAT $groups $rc $(head -1 /out/$role.txt)"
done
kill "$seat_pid" || :
wait "$seat_pid" || :
