#!/usr/bin/bash
# Invoked only by kernel/build-guest.sh inside the lab's networkless QEMU guest.
set -euo pipefail
[[ $UID == 65534 && $HOME == /build/home && -d /build/source && -d /lab/vendor ]]
cd /build/source
export ARCH=arm64 KBUILD_BUILD_USER=lab KBUILD_BUILD_HOST=virt KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='2026-12-31 00:00:00 UTC'
tar -xJf /lab/linux.tar.xz --strip-components=1
make -s KCONFIG_ALLCONFIG=/lab/guest/virt.config allnoconfig
make -s olddefconfig
cp .config /out/generated.config
while read -r opt; do
    grep -Fxq "$opt" .config || { echo "Missing $opt"; exit 4; }
done < /lab/guest/virt.config
[[ ! -e include/linux/wakeup_reason.h && ! -e include/trace/hooks/cpuidle_psci.h ]]
uname -m > /out/toolchain.txt
gcc -dumpfullversion >> /out/toolchain.txt
make -s kernelrelease >> /out/toolchain.txt
make -s -j4 Image modules > /out/kernel.log 2>&1
[[ -s arch/arm64/boot/Image && -s Module.symvers ]]
awk '{print $2}' Module.symvers | sort > /out/kernel-exports.txt

# Keep failures in the original and adapted full builds. The host must account
# for each compiler error and each unresolved reference before accepting them.
for phase in original adapted; do
    root="$HOME/$phase/xring-modules"
    mkdir -p "$root"
    cp -R /lab/vendor/. "$root/"
    if [[ $phase == adapted ]]; then
        cp -R /lab/changes/. "$root/"
    fi
    if make -j4 -k M="$root" modules > /out/$phase.log 2>&1; then
        echo "Unexpected full success: $phase"
        exit 5
    else
        echo "$?" > /out/$phase.status.txt
    fi
    for kbuild in "$root"/{drivers,secure}/*/Kbuild; do
        while read -r obj; do
            f="$(dirname "$kbuild")/$obj"
            if [[ -f $f ]]; then
                readelf -h "$f" > /out/$phase.$obj.header
                nm -a "$f" > /out/$phase.$obj.nm
            fi
        done < <(awk '/^obj-m \+= /{print $3}' "$kbuild")
    done
    if [[ $phase == original ]]; then
        power="$root/drivers/pm_comm"
        cp /lab/intermediate/pm_comm.c "$power/pm_comm.c"
        if make M="$power" xr_pm_comm.o > /out/one-header.log 2>&1; then
            echo "Unexpected header control success"
            exit 6
        else
            echo "$?" > /out/one-header.status.txt
        fi
    fi

    # Fresh build of the same six complete modules on both sides. The full
    # eleven-module group above includes the clock and reset providers too.
    make -s M="$root" clean
    cp /lab/guest/serial.Kbuild "$root/Kbuild"
    make -j4 M="$root" modules > /out/$phase-serial.log 2>&1
    for f in "$root"/{drivers,secure}/*/*.ko; do
        name=$(basename "$f")
        readelf -h "$f" > /out/$phase.$name.header
        readelf -p .modinfo "$f" > /out/$phase.$name.txt
    done
    objcopy -O binary -j .text "$root/drivers/uart/xr_uart.ko" "$HOME/uart.text"
    [[ -s $HOME/uart.text ]]
    sha256sum "$HOME/uart.text" | cut -d' ' -f1 > /out/$phase.uart-text.txt
done
