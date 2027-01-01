# Reproducing the Yingtian deployment trials

[Tool guide](../README.md) · [中文说明](../README.zh-CN.md) · [Saved results](../evidence/) · [Retail checklist](../../docs/retail-runbook.md)

These trials use an ARM64 Mac, an Android emulator and separate QEMU Linux guests. They answer three questions. Can the assistant work with the pinned apps, can an offline Linux userspace run normal development tools, and can its checks detect known failures? A retail tablet, its display driver and the Apple operating systems remain untested.

## Check a checkout offline

Run from the repository root with Python 3.9 or later, without `-O`. These commands read the saved trial results, rebuild the portable program in memory, check its SHA-256 and run the tool tests. They need no SDK, emulator, package cache or tablet.

```sh
python3 -B -m deploy.lab.verify
python3 -B -m unittest discover -s tests -p 'test_deploy*.py'
```

The [verifier](verify.py) compares each record with explicit expectations including failures. Changing the portable code changes its digest. To repeat the underlying work, use a separate checkout and run one guest at a time as a normal host user. Keep `.work/` private. Each launcher creates a new folder under `.work/results/`, prints the path and validates the result before returning. Never run the guest payloads or `init.sh` on your computer or tablet.

## Android

Follow the [SDK setup](../../idroid/phase2/REPRODUCE.md). The tested layout uses `idroid/.work/phase2/tools/android` with its emulator, platform-tools and `system-images/android-37.2/default/arm64-v8a`. Use the matching SDK binaries. The harness imports the earlier lab's AVD launcher.

```sh
export ANDROID_HOME="$PWD/idroid/.work/phase2/tools/android"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
python3 -m deploy prepare all --fetch --apksigner "$ANDROID_HOME/build-tools/37.0.0/apksigner"
for profile in host swiftshader low-memory
do
  for guest in iPadOS macOS
  do
    python3 -m deploy.lab.android --profile "$profile" --guest "$guest" || exit 1
  done
done
```

The [Android harness](android.py) uses a private ADB server, checks emulator identity and runs as shell UID 2000. First it checks that the normal retail install command rejects the emulator. Only the lab then tests the lower-level installation routine in that disposable guest. It re-reads both APKs, rejects replacement, skips repeats and observes the switcher's refusal without privileges. Each guest also round-trips three exported files totaling 2,097,159 bytes, rejects a changed copy, and rescans Android services, display, Wi-Fi switch and battery.

The harness can encounter an online release notification. It dismisses a recognized sheet with Back. It selects a verified row on the iDroid welcome screen, taps Start and reads the app's own setup check. It stops before any firmware download. The profiles below refer to emulator settings.

| Emulator | iPadOS 27.2.1 | macOS 27.2.1 |
| --- | --- | --- |
| Host graphics, 8192 MiB | Drawing check passed | Drawing check passed |
| SwiftShader, 8192 MiB | Incomplete graphics support | Incomplete graphics support |
| SwiftShader, 3072 MiB | Low memory | Low memory |

The app displayed 10.5 GB to download and 39.5 GB of space for iPadOS, and 13.7 GB and 51.3 GB for macOS on the larger guests. The assistant uses the higher [upstream recommendations](https://github.com/tiann/iDroid/blob/666fa2a1caaedbe0404ad2f207abed73b1f880b3/README.md). A guest's drawing check cannot predict window performance, thermal limits or [XRING driver behavior](https://github.com/TeslaZY/iDroid/blob/31e3dabffc3c66d01e780ddb2f755d787cf554b0/docs/gpu/xring-o3-next.md).

## Linux transaction

Build the [comparison lab](../../comparison/README.md#rebuilding-the-linux-tests) including the desktop test first. This prepares the pinned sources, ARM64 guest, kernels, package tools and graphics fixtures. The full dependency trial also uses a new 14 GiB sparse scratch disk, a read-only package disk, and temporary copies of its inputs. Allow additional space for these and for unpacking.

```sh
python3 -m deploy prepare linux --fetch
python3 -m deploy linux-cache --fetch
pool=.work/deploy/linux-cache
python3 -m deploy.lab.resolve --dbs "$pool" --pool "$pool"
```

The [base](../arch.json), [metadata](packages.json) and [transaction](../linux.lock.json) pin one snapshot. Mirrors roll forward. If exact files disappear, supply saved copies using `linux-cache --from-dir DIR`. Replacing a pin changes the experiment. To test just the base and dependency plan, cache the `base` and `metadata` sections and omit `--pool`.

1. The guest verifies the [Arch Linux ARM base](https://archlinuxarm.org/about/downloads), including a wrong-input control. It checks the staged BoomJY layout, runs the builder's help command and checks the syntax of five shell scripts.
2. The [solver](packages.py) reads the base's local package database and uses [pacman print mode](https://man.archlinux.org/man/pacman.8.en). It compares the [BoomJY inputs](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/build-rootfs-inner.sh) and the [Android package list](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/install/omarchy-aarch64-android.packages) from [Omarchy PR 22206](https://github.com/omacom/omarchy/pull/22206). All ten platform targets are present in the combined transaction. A deliberately nonexistent package must fail.
3. The [userspace test](userspace.py) verifies 613 package signatures and checks each package's name, version and architecture. It expects 98 core, 481 extra and 34 Omarchy packages. The signing fingerprints are pinned against the [Arch Linux ARM](https://archlinuxarm.org/about/package-signing) and [Omarchy](https://github.com/omacom/openpgpkey/blob/main/README.md) keys. The portable cache check itself only validates file sizes and hashes.
4. Only `/usr` is unpacked from the base and 610 archives with that tree. No package hooks or full system installer run. Under UID 65534, the [probes](probe.py) exercise shell and tool startup and edit a Python program with headless Neovim, run it and stage it in a new Git repository. The desktop trials below use their own image.

## Graphics and sleep

```sh
python3 -m deploy.lab.desktop --track stable
python3 -m deploy.lab.desktop --track edge
```

The offline software path reports a software Vulkan adapter and draws three [EGL](https://docs.mesa3d.org/egl.html) / GLES frames with 6,144 verified pixels each. Disabling the test drivers produces an unavailable result. Enumeration and drawing run independently.

The [ELF reader](../linkage.py) compares the Venus client's `DT_NEEDED` entry with the library's `DT_SONAME` without loading either file. These are the measured combinations.

| Fixture | Client needs | Result |
| --- | --- | --- |
| Raw transaction | `libdisplay-info.so.3` | Only .4 is present. The loader fails and the tool reports `missing`. |
| Stable desktop with the [upstream compatibility link](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/build-rootfs-inner.sh#L168-L170) | .3 | The link resolves to an object named .4 internally. The tool reports `different`. |
| Edge desktop | .4 | The internal name matches. The tool reports `matched`. |

The link exists only in the disposable lab fixture. A different internal name merits checking ABI compatibility. A match alone cannot prove a working driver. The tool makes no library changes.

In both desktop tracks the [terminal harness](terminal.py) runs the portable program without capabilities, checks refusal without a terminal and takes a paired measurement around two guest `s2idle` cycles. It cross-checks the counter with the existing [window, color and input test](../../comparison/guest/hybrid.py). The test uses software presentation. Vendor power readings remain unknown. Retail lid behavior, battery drain, GPU acceleration and recovery of Android services still need measurements on hardware.
