# BoomJY and upstream Omarchy on Xiaomi Pad 9 Pro Max

[中文完整报告](README.zh-CN.md) · [Linux results](results/comparison.json) · [Rebuilds](results/build.json) · [AOSP results](results/avd.json) · [Input digests](inputs.json)

The January 1, 2027 snapshot compares [BoomJY v1.1.4](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/releases/tag/v1.1.4) with [Omarchy PR #22206](https://github.com/omacom/omarchy/pull/22206) and its [read-only gesture follow-up](https://github.com/omacom/omarchy/pull/26044). Both PRs were open at the time of the comparison. The primary question is what has to work for someone to leave an Android drawing session, write code in Linux and return safely.

**These measurements use a Mac mini and disposable ARM64 guests. No retail tablet was tested.** Their kernel is a Linux 6.18.71 build for QEMU `virt`. A passing check can require reproducing a specific failure. The data provides no estimates of Mali speed, battery life or reliability on the tablet.

## Two environments

BoomJY runs an Arch Linux ARM user space under the existing Android kernel. Its [supervisor](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/o3-native#L626-L724) suspends control of the display by Android services, runs a desktop session and attempts to restart those services. This requires an already privileged Android environment. Its [build settings](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/build-rootfs-inner.sh#L27-L43) include access to the general input group and unrestricted passwordless sudo. Treat this as a high-trust environment. Save open work before switching.

The [upstream installer](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/install/hardware/android/xiaomi-yingtian.sh) layers device support over Android GKI, vendor resources and Linux services. It expects a suitable boot environment. Neither checkout supplies a tested, independently bootable mainline kernel for this tablet. The QEMU and Android emulators are test infrastructure.

| Test | What we observed | What remains open |
| --- | --- | --- |
| Return to Android | With one missed start for each of three simulated services, the release wrote a completion marker anyway. A readiness check and a single watchdog pass recovered 3/3 transient failures. Persistent faults remained. | On-device timing, compositor ownership, input and data continuity |
| Wi-Fi | [Issue #3](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/issues/3) was closed following a reported fix. The [recorder](guest/network.py) showed error suppression on cleanup and reconnect, and a duplicate rule attempt on numeric priority lines. | Android's actual default network, DNS and firmware state |
| Cover | A synthetic hall switch triggered a lock request, zero brightness and a temporary GPU ceiling of 238.74 MHz in all three profiles. The original limits returned on opening. Kernel success delta was zero. | Physical wake sources, lock timing, idle current and charger/dock behavior |
| Manual suspend | Both command wrappers requested `o3-do-suspend`. Neither it nor `o3-backlight-rearm` was found in the scanned archives or package lists. A recorder refused the missing helper with status 127. | Extra files on a particular installation |
| Gaming | Bash `exec` replaced the release launcher. Its exit cleanup did not run in nine tests. Simply waiting for the foreground task ran cleanup but left a different GPU governor in six. A second invocation can also undo the boost early. | Lifetime of a real Steam client, games and thermals |
| Touch input | With high-range uncalibrated axes, 16/16 tiny 1 mm movements triggered BoomJY gestures. A signature-specific fallback gave 0/16 and kept 16/16 full swipes. Only #26044 opened a read-only panel. | Actual device axes, access and rotation |
| Accessories | Real libinput handled one-finger motion and two-finger scrolling with either fix. Only the [upstream rules](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/usr/share/libinput/99-omarchy-yingtian.quirks) handled the simulated second-finger palm mislabel. With the hardware database active, all three pen IDs delivered tip and pressure changes. | Pen latency, palm rejection, tilt and physical keyboard firmware |
| GPU and desktop | The [launcher](guest/launch.py) displayed two correct frames with direct llvmpipe. With the release Venus variables and no usable physical GPU, Hyprland aborted while the wrapper returned zero. | Android Vulkan, PanVK, DSI scanout and external displays |

Two power controls expose silent mismatches. If the model backlight comes on just before the lid-open handler, all three profiles retain the standby ceiling. Explicitly calling the release's already-lit sync branch restores each ceiling without changing the brightness. This is an imposed ordering. Its incidence on hardware is unknown. With only the GPU cap write blocked, the service accepts 35 other writes and reports performance while the old ceiling remains. A failed state-file write can also leave the selected and persisted profiles different.

The [graphics test](guest/compare.py) compares both client configurations with two package builds. Stable `1:26.3.1-1` requires `libdisplay-info.so.3`. A real .3 library in a private path and the project's guest-only .3 → .4 link both passed the rendering and two synthetic EDID checks. This does not establish ABI compatibility. The control build `1:26.3.1-8` needs .4 directly. Each working CPU path reproduced 3 × 6,144 pixels, failed when the service went away and worked again for a new client after restart.

The [combined test](guest/hybrid.py) keeps the local software compositor and DHH sleep hooks fixed. Default Wayland presentation failed before the first visible frame. With software presentation on the application side, the same window survived two real guest `s2idle` cycles with correct colors and taps on each side of the locks. This experiment does not exercise the complete BoomJY runtime. Forcing the compositor itself through software Venus produced DRM import errors and variable failures. Those two additional stable-track diagnostics are recorded separately in `desktop.launch.software*`.

## Quick verification

From the repository root, using Python 3.9+ and the standard library, run the following offline.

```sh
python3 comparison/verify.py
python3 verify.py --mobile
python3 -m unittest discover -s tests -p test_comparison.py
```

[Checksums](results/SHA256SUMS) catch accidental edits to saved reports. [Semantic checks](verify.py) also validate negative controls, independently of the hashes. Neither authenticates a third-party report. The [tests](../tests/test_comparison.py) deliberately change results to make sure the verifier rejects false positives.

## Rebuilding the Linux tests

Use an isolated checkout and the [ARM64 host requirements](../docs/vm.md#requirements). We used QEMU 11.2.0 with HVF. Run one guest at a time. Keep `.work` private and run the launchers without sudo. Never execute the guest payloads directly on a host or tablet.

```sh
python3 comparison/study.py --only archives --fetch
python3 vm/build.py --fetch --skip-plugin
python3 kernel/compile.py --fetch --suspend
python3 kernel/compile.py --fetch --udmabuf
python3 comparison/study.py --desktop --fetch
```

The last command runs four guests and prints the path to a new `comparison.json`. Use that path in place of `RUN_DIRECTORY/comparison.json` below. With cached inputs, omit `--fetch`. The separate [upstream baseline](../docs/gpu-power.md) can be repeated with `python3 mobile/trial.py core --fetch`. The [power](../evidence/power.json) and [combined](../evidence/combined.json) baselines matched byte for byte on rerun.

```sh
python3 comparison/verify.py --run RUN_DIRECTORY/comparison.json
```

- `--only archives` compares the source and distribution in memory without booting Linux. The release included 177 regular files. 141 matched exactly. The other 36 differed only by newline encoding. Only selected, hash-checked files are staged for the guest.
- `--only stable` includes the input, game, power, switching, archive and build tests. `--only edge` runs the second graphics build. Without `--desktop` the window and wake tests are omitted. Partial runs cannot satisfy the full verifier.
- The optional `--index` checks the exact [stable file list](https://pkgs.omarchy.org/stable/aarch64/omarchy.files) cached as `.work/compare/omarchy.files`. It contained 541 package entries at capture. Its digest is pinned, so a newer live index cannot silently replace it. Omitting this option skips just this historical index check. Two actual package archives are inspected either way.
- Inputs are pinned in [this experiment](inputs.json), the [VM lock](../vm/inputs.lock.json), [mobile packages](../mobile/inputs.json) and the [touch follow-up](../third_party/omarchy/refresh.json). If a rolling mirror drops a file, supply the exact cached file at the path printed by the launcher. A different version needs its own comparison.
- For the launcher tests the guest uses the release shell launcher and both preload libraries built from source, four device Lua files, Omarchy's XKB rules and upstream base config. Optional Android daemons and tablet autostart are excluded. `Virtual-1` replaces the physical panel. The input tests measure actual Linux uinput and libinput behavior with constructed events. Files, command recorders and service stubs replace vendor hardware, game clients, Android state, Wi-Fi and lock commands. See the [guest sources](guest/).

## Android build and rejection path

These are separate tests. Building does not sign or install anything. The AVD test installs the digest-pinned release APK into an ephemeral emulator with no root grant, restricted networking, a dedicated ADB server and no physical device selection. The switcher's first screen and retry both reported failure. There is no Android success-path claim.

For [android.py](android.py), point the variables below at existing toolchains. The compiler inputs are the upstream ZIP and release APK in `.work/compare`. `--fetch` verifies the digests on both downloads. It does not install SDKs or accept licenses.

| Variable | Toolchain used |
| --- | --- |
| `ANDROID_HOME` | Android platforms 34 and 37.0, build-tools 30.0.3, 34.0.0 and 37.0.0 |
| `JAVA_HOME` | JDK 21.0.12.1 |
| `JAVA8_HOME` | Amazon Corretto `1.8.0_514`, used for javac only. [Corretto download reference](https://docs.aws.amazon.com/corretto/latest/corretto-8-ug/downloads-list.html) |
| `ANDROID_NDK_HOME` | NDK r30, `30.0.16248370` |
| `NDK27_HOME` | NDK r27c, `27.2.12479018` |
| `NDK29_HOME` | NDK r29, `29.0.14206865` |

```sh
python3 comparison/android.py --matrix --matched --javac8 --fetch
```

[NDK version history](https://developer.android.com/ndk/downloads/revision_history) and the [D8 documentation](https://developer.android.com/tools/d8) describe the toolchains. The base command builds eight native programs for API 29 and 37 and compiles the switcher for platform 37.0. `--matrix` adds two D8 versions on platform 34. `--javac8` changes only the Java source compiler for the platform 34 / D8 30.0.3 pair. That combination reproduced every byte in the four unsigned payload files, including `classes.dex`. The release itself passed v3 signature verification. No author key or signature is reproduced.

`--matched` repeats the seven shipped host builds using the recorded NDK revisions and linker argument order. [The comparator](native_match.py) checks section contents and attributes, including addresses and sizes, while allowing file offsets to differ. All `SHF_ALLOC` sections matched. None of the seven complete binaries were byte-identical on macOS. Differences were confined to compiler/linker comments, some symbol tables and associated file layout. This comparison establishes only reproducibility. No distributed bridge was run.

The existing [isolated ARM64 AVD helper](../idroid/phase2/android_vm.py) uses the SDK under `idroid/.work/phase2/tools/android`. See [setup](../idroid/phase2/REPRODUCE.md). We used emulator 37.3.10, platform-tools 37.0.3 and `system-images/android-37.2/default/arm64-v8a` revision 8. Use a regular Python invocation with assertions enabled.

```sh
python3 comparison/switcher_avd.py
python3 comparison/verify.py --build BUILD_DIRECTORY/build.json --avd AVD_DIRECTORY/avd.json
```

Replace the last two paths with the ones reported by the build and AVD runs. The comparison uses exact saved results, including tool versions. Build artifacts, upstream archives, SDKs and emulator logs remain outside version control.

## Observing a tablet

Use an ordinary user in an already running Linux session. The [witness](witness.py) needs only Python. It reads bounded fields from system state, with no writes, input event reads, network requests or power commands.

```sh
python3 comparison/witness.py
python3 comparison/witness.py --pair
```

For the second command, perform one action manually, return to the same terminal and press Enter. Keep lid and game trials separate. The counters are system-wide. `recorded` indicates at least one success with no failures. `none-recorded` means both counters stayed put. `some-failed` indicates a failure. `unknown` covers missing or decreasing counters. An empty `power_changed` list must be read alongside `power_unknown`. A udev hint describes metadata, not necessarily the kernel's applied resolution. A socket proves neither availability nor frame delivery.

Back up work before any real session switch. Check Android UI and actual network access separately on return. Never assume a screen-off event is suspend. Skip forced DPMS commands on the BoomJY backlight path. Hardware testing should cover the first input after wake, light and heavy pen strokes, idle current, real GPU identity, docking and repeated switches.

## Source boundaries

[The release source](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/tree/aa31162033b2742ee28d9b587c0bdc806160958c) and [Omarchy](https://github.com/omacom/omarchy/tree/854aa42cf152c425b29e6eb726f00012027e9c99) retain their respective licenses. No firmware, APK, raw event traces, device images or additional third-party binaries are shipped here. All behavioral changes are isolated experiments. They have not been submitted upstream.
