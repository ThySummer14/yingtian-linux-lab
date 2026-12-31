#!/usr/bin/bash
set -eu
[[ -r /lab/guest/result.sh && $(id -un) == greeter ]]
grep -qw yingtian_lab=1 /proc/cmdline
printf 'identity=greeter\nterminal=%s\n' "$(tty)" > /run/probe/reached
exec /usr/bin/sleep 10
