#!/usr/bin/bash
set -euo pipefail
[[ $UID == 65534 && -r /lab/guest/virt.config && -d /build/source ]]
cd /build/source
echo "LAB_KERNEL $(uname -m) $(gcc -dumpfullversion)"
tar -xJf /lab/linux.tar.xz --strip-components=1
export ARCH=arm64 KBUILD_BUILD_USER=lab KBUILD_BUILD_HOST=virt KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP='2026-12-31 00:00:00 UTC'
make -s KCONFIG_ALLCONFIG=/lab/guest/virt.config allnoconfig
# Kconfig only allows disabling VT with EXPERT enabled. Apply it in both builds.
scripts/config --enable EXPERT
if grep -qx 'CONFIG_VT=n' /lab/guest/virt.config; then
    scripts/config --disable VT --disable FRAMEBUFFER_CONSOLE
fi
make -s olddefconfig
grep -qx 'CONFIG_EXPERT=y' .config
for opt in CONFIG_BLK_DEV_INITRD CONFIG_RD_GZIP CONFIG_DEVTMPFS CONFIG_BINFMT_ELF \
           CONFIG_SERIAL_AMBA_PL011_CONSOLE CONFIG_PCI_HOST_GENERIC CONFIG_VIRTIO_BLK \
           CONFIG_EXT4_FS CONFIG_TMPFS CONFIG_DRM_VIRTIO_GPU CONFIG_INPUT_UINPUT CONFIG_INPUT_EVDEV CONFIG_RTC_DRV_PL031 CONFIG_RTC_HCTOSYS; do
    grep -q "^$opt=y$" .config || { echo "Missing $opt"; exit 4; }
done
echo "LAB_KERNEL configured=$(make -s kernelrelease)"
make -j4 Image > /out/compile.log 2>&1 &
job=$!
while kill -0 "$job" 2>/dev/null; do
    sleep 8
    tail -1 /out/compile.log
done
wait "$job" || { tail -45 /out/compile.log; exit 5; }
cp arch/arm64/boot/Image /out/Image
cp .config /out/virt.generated.config
sha256sum /out/Image
# Device support is assessed at the level of driver match strings, not board bootability.
grep -rilE 'xring[,_-]o3|xiaomi,xring|xring,dpu-kms|xring,o3,usb-reset' arch/arm64/boot/dts drivers > /out/xring-direct-hits.txt || :
echo "LAB_KERNEL_READY"
