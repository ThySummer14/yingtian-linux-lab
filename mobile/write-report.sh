#!/usr/bin/bash
# Copy the guest's private result, verify it and let the host verify it again.
set -eu -o pipefail
[[ $UID == 0 && -f /lab/guest/clockcheck.py && $(stat -f -c %T /) == tmpfs ]]
[[ $(uname -r) == *-yingtian-lab-suspend && $(cat /sys/block/vdd/serial) == lab-output ]]
grep -qw 'yingtian_lab=1' /proc/cmdline
grep -Eq ' phase=(plain|shared|power|resume)( |$)' /proc/cmdline
result=$(mktemp /run/result-XXXXXX)
tar -C /out -cf "$result" .
size=$(stat -c %s "$result")
(( size > 0 && size <= 16 * 1024 * 1024 ))
dd if="$result" of=/dev/vdd bs=64K conv=fsync status=none
sync
cmp -n "$size" "$result" /dev/vdd
if [[ -S /run/udev/control ]]; then udevadm settle --timeout=8; fi
digest=$(sha256sum "$result")
echo "LAB_OUTPUT $size ${digest%% *}"
