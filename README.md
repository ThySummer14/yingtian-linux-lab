# Yingtian · Xiaomi Pad 9 Pro Max

**[中文说明](README.zh-CN.md)** · [Deployment assistant](deploy/README.md) · [Retail checklist](docs/retail-runbook.md) · [Reproduce the trials](deploy/lab/README.md) · [Graphics and recovery](continuity/README.md) · [Source notes](docs/references.md)

Yingtian is an independent lab for the Xiaomi Pad 9 Pro Max. The goal is to keep HyperOS and existing artwork, use Linux for development, and return to Android with work intact. A separate path explores iPadOS and macOS through iDroid.

**Assistant v0.2.0 · No retail tablet tested.** The assistant can inspect a device, back up exported work and verify pinned software. With explicit confirmation it can perform a first install of either iDroid or OmarchySwitch on Android. It does not obtain root, unlock the bootloader, flash partitions or replace installed apps. This repository contains no complete operating system image.

## Try the deployment assistant

Use Git and Python 3.9 or later on macOS or Linux. Once the repository is on disk, creating and checking a lightweight kit works offline. No tablet, administrator account or Android SDK is required for the preview.

```sh
git clone https://github.com/ThySummer14/yingtian-linux-lab.git
cd yingtian-linux-lab
python3 -m deploy make-kit --dest Yingtian-0.2.0
python3 -m deploy check-kit Yingtian-0.2.0
python3 -B -m deploy.lab.display --kit Yingtian-0.2.0
python3 -B -m deploy.lab.display --kit Yingtian-0.2.0 --check
```

Open **`预览.html`** in the new folder to switch between the Linux, macOS and iPadOS tabs. The Chinese preview uses sample data. Copying a command leaves the device untouched. On macOS, double-click **`启动.command`** and select `1` for a walkthrough, or run `python3 -m deploy guide` from the repository root.

<details>
<summary>View a screenshot of the offline preview with sample data</summary>

![Yingtian sample report in Chinese. The left column lists device details. The Linux tab shows the MilinOS KDE file checks, storage and startup conditions.](deploy/preview.png)

</details>

The base kit is about **425 KB** before adding the companion. Three optional upstream files add about 70 MB. A full kit with the pinned Linux package cache takes about 2.59 GB. Read the [cache and version notes](deploy/README.md#optional-linux-cache) before downloading the larger inputs.

## Try a drawing or a model

Select `18` in the guide or generate the six files below. Open `screen.html` to drag the translucent card across a ring or test pen input. Open `layers.ora` in Krita and import `studio.obj` with the adjacent `studio.mtl` in Blender. No personal artwork is read.

```sh
python3 -m deploy samples --dest Yingtian-Demo
python3 -m deploy gpu-check --example
python3 -m deploy display windows
python3 -m deploy milin
```

<details>
<summary>View the interactive test page</summary>

![A translucent card moves across the orange ring. A second tab checks pen input.](deploy/sample-preview.png)

</details>

## What has been tested?

| Goal | Evidence from emulators and virtual machines | Needs a retail tablet |
| --- | --- | --- |
| Keep Android and artwork | Exported test files were copied, restored to a fresh folder and read back. The assistant rejected a changed copy. | Reopen real projects in their original apps and check layers, brushes, pen pressure and shortcuts. |
| [Linux and Omarchy](comparison/README.md) | The lab verified 613 package signatures, edited Python in Neovim, ran the program and staged it in Git on ARM64. [Two software-rendered desktops](continuity/desktop.md) completed 14 suspend and resume cycles in total. A second terminal could reattach to Vim in tmux after a graphics disconnect. | Start Linux on the Android kernel, exercise XRING O3 graphics and lid wake, then return to a working Android session. |
| [MilinOS KDE](docs/milin-and-omarchy.zh-CN.md) | Checked the four release files. In an isolated ARM64 userspace, two Krita exports matched pixel for pixel. Two Blender builds rendered 16 expected material previews over OpenGL and Vulkan. The software desktop independently showed all 16 changes. | XRING drivers, KWin handoff, pressure, thermals and sustained frame pacing |
| [iPadOS and macOS](deploy/lab/README.md#android) | Twelve iDroid v0.15.2 setup checks across 4 KiB and 16 KiB Android guests. Both options passed the host graphics drawing check and identified limited software graphics and low RAM. | Complete the in-app setup and test windows, input, graphics and sustained performance. macOS support is experimental. |

**The setup checks stopped before any Apple firmware download.** No Apple desktop boot or tablet frame rate was measured. The Linux work compares [BoomJY v1.1.4](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/releases/tag/v1.1.4) with the [Omarchy Android work](https://github.com/omacom/omarchy/pull/22206). The Android switcher and package cache alone cannot start a Linux desktop.

With an authorized tablet, [scan first](deploy/README.md#on-a-tablet), export your work and test a restore. Backups are plaintext copies of selected exports. Keep originals and leave used kits, private backups and raw logs out of public repositories.

## What would bootloader unlocking change?

[Boot checklist and next steps](docs/boot-next.zh-CN.md) · [Firmware boot](continuity/boot/README.zh-CN.md) · [Stock Linux and virtual UFS](continuity/ufs/README.zh-CN.md) · [UniXNU-XRING handoff](continuity/handoff/README.zh-CN.md)

The unmodified Linux kernel from the yingtian OTA booted Arch from read-only virtual UFS disks in QEMU. A keyboard and pointer test opened a two-layer drawing and checked both rendered frames. The EFI probe also returned control to a Linux boot after restoring the virtual device tree. An unlocked device still needs a compatible boot path, drivers and a reliable recovery option. Neither the custom kernel path nor independent macOS boot has been demonstrated on our tablet model in these trials. iDroid itself does not require an unlock.

## Inspect a frame

Open **`画面实验.html`** in the kit to inspect the [window trials](continuity/window/README.zh-CN.md). The page redraws the reference pattern in your browser and reads the measured counts from verified records. It has its own check. The original kit manifest and portable program stay unchanged.

<details>
<summary>Preview the partial update and the release counter</summary>

![Offline display companion. The green update changes exactly 6,633 pixels. The reference matches and the first frame is free.](deploy/lab/display-preview.png)

</details>

- **Android** · Four supported emulator configurations delivered and retired 512 frames. The tests separately checked 128 orientations of retained frames. The [two-process test](continuity/ipc/README.zh-CN.md) separately checks whether an old release can retire the current image. In 12 of 48 single-image controls, adding a transaction-committed listener to the clear coincided with no release callback in five seconds. All 48 windows returned to their background color. The tablet symptom remains unconfirmed.
- **macOS** · Our [panel argument replay](continuity/panel_size/README.zh-CN.md) reproduced a 3408 × 2272 request reaching the graphics service as 2560 × 1706 on v0.15.2. The code merged in #6278 passed matching sizes. We also checked [cursor-only updates](continuity/timing/README.zh-CN.md) and [transient allocations](continuity/transient/README.zh-CN.md) without inferring physical frame rates.
- **Linux** · The [Portal and GNOME rotation trial](continuity/portal_orientation/README.zh-CN.md) placed one of seven synthetic pen samples outside the canvas. An experimental patch kept all seven inside. MilinOS KDE and Omarchy still need their own hardware tests.

## What HXNU contributed

[Standalone graphics experiments](continuity/README.md) cover rounded corners, static images and partial updates. An adapted ARM64 test service using the iDroid v0.15.2 Reims library completed full-size portrait and landscape readbacks and reconnected in four emulator configurations. Two others lacked required Vulkan features. The HXNU prerelease requires an unlocked bootloader. We have no bootable image for this tablet.

The new [device checks](continuity/README.md#on-a-tablet) cover contradictory GPU readings and the return to Android. The assistant now includes these checks, a MilinOS file check and a comparison of two iDroid logs. Native probes and lab environments stay in the repository.

[Composition tests](continuity/reims/composition.zh-CN.md) used original Metal shaders and checked 64 frames across two Android buffer paths. These cover rounded corners, retained textures and partial redraws. [A separate look at the VM demo](docs/avm-video.zh-CN.md) explains the evidence needed for Apple Account and App Store access.

## Try it offline

Run these checks from the repository root. They read stored evidence without starting a VM or accessing your input devices.

```sh
python3 -B -m continuity
python3 -B -m deploy.lab.verify
python3 -B replay.py
python3 -B verify.py
python3 -B -m unittest discover -s tests
```

- `continuity` checks the main graphics, desktop and recovery records. Use `python3 -B -m continuity --demo` for a sample assessment or `--scan before/device.json` for a saved scan.
- `deploy.lab.verify` checks the [deployment evidence](deploy/evidence/), Linux transaction and [portable program digest](deploy/evidence/portable.sha256). See [full reproduction](deploy/lab/README.md) for live Android and Linux runs.
- `replay.py` runs selected functions from two pinned gesture helpers with synthetic frames. Expect 16 dispatches, 16 no-action cases and 16 restart comparisons. Only the patched helper discovers a read-only device.
- `verify.py` includes two `KNOWN FAILURE` results. The default graphics path failed to present a window, and Hyprgrass crashed on desktop exit.
- The tests modify copies of records and files to check rejection paths. See [VM requirements and commands](docs/vm.md) to rebuild the Linux guests on a supported ARM64 host.

## Switching from Android and closing the lid

The [BoomJY v1.1.4 and Omarchy comparison](comparison/README.md) covers Android handoff, graphics startup, sleep, game exit, pen and touchpad input. In the ARM64 fixture the backlight went dark while the kernel stayed awake. A desktop launcher also returned success after its compositor aborted. The tests check the resulting system state and visible frames independently.

Run `python3 comparison/verify.py` offline to check the [reports](comparison/results/). A separate [read-only tool](comparison/witness.py) can compare observations inside an existing tablet Linux session.

[Graphics and wake-up](docs/gpu-power.md) · [Follow-up fixes](docs/followup.md) · [Measurements](evidence/)

## How does iDroid select a GPU driver?

**Start with automatic selection.** The [earlier iDroid lab](idroid/README.en.md) compared official v0.15.1 with TeslaZY’s tablet branch in 2,880 Java scenarios per branch. On a simulated fresh O3 configuration both tried the system Vulkan driver first. The tablet branch preferred Reader in some macOS cases.

The assistant now pins [official v0.15.2](https://github.com/tiann/iDroid/releases/tag/v0.15.2). The [release comparison](deploy/lab/README.md#release-comparison) found the same two graphics patches and bundled Panfrost driver, along with changed graphics clients. The announced icon fix concerns Adreno 650. Picture quality and frame rates on XRING O3 still require a tablet.

```sh
python3 -B idroid/verify.py
python3 -B idroid/survey/verify.py
python3 -B idroid/phase2/verify.py
# Optional offline replay with JDK 21
python3 -B idroid/phase2/replay_matrix.py
```

[100-repository survey](idroid/survey/README.md) · [Results and open failures](idroid/phase2/RESULTS.md) · [Reproduction guide](idroid/phase2/REPRODUCE.md) · [Source credits](idroid/phase2/vendor/README.md)

## Does a running window survive suspend?

**Yes, with CPU rendering and software presentation in QEMU.** The [combined experiment](evidence/combined.json) keeps the same window open through two logind suspend cycles. Before sleep and after each unlock, the compositor shows the expected colors and the app gets one press and one release. The lock uses a test client and the wake source is a virtual alarm.

[One window path failed](evidence/wsi.json) even before suspend. With both stock and Omarchy Mesa against a Linux software server, the first buffer failed to attach under the default presentation settings. Mesa's software path displayed both changing frames on either side of the failure. [See what was measured](docs/gpu-power.md), including a touch recovery script that can return success without an input device. **Mali acceleration, physical wake-up and battery life remain open.**

## What changed upstream

**Can a normal user tap a window yet lose three-finger gestures?** Yes, in this ARM64 guest. The compositor can send touch events to a window even when a separate gesture service cannot open the touch device. Here you can replay that distinction and test two proposed fixes.

[PR #26041](https://github.com/omacom/omarchy/pull/26041) added targeted read access and changed evdev discovery. The project bot [continued it](https://github.com/omacom/omarchy/pull/26041#issuecomment-8249550853) in [#26044](https://github.com/omacom/omarchy/pull/26044) with an additional refresh for already registered input devices. [The follow-up commit](https://github.com/omacom/omarchy/commit/cd2e3d7e39f04cfad82155fa186d61144ae9f937) has the original contribution as its direct parent. The lab compares the three immutable revisions independently of PR status.

| ARM64 guest observation | [Base](https://github.com/omacom/omarchy/commit/854aa42cf152c425b29e6eb726f00012027e9c99) | [Original change](https://github.com/ThySummer14/omarchy/commit/439286f53e524efd14ce5a84a89a3145840cecb6) | [Follow-up](https://github.com/omacom/omarchy/commit/cd2e3d7e39f04cfad82155fa186d61144ae9f937) |
| --- | --- | --- | --- |
| Focused tablet checks passed | 18 | 19 | 20 |
| Gesture trackers after a device event | 0 | 1 | 1 |
| Four fingers move a terminal, three switch back | Neither action | Both | Both |
| Horizontal swipes across four display transforms | Rotation sweep skipped | 16/16 | 16/16 |
| Existing owner with fresh groups, panel already present, live setup only | Separate control omitted | Cannot read | Read only |
| Normal compositor exit status | 0 | 0 | 0 |

The key test is [live setup](evidence/live.json). Running a deferred install first also refreshes input devices and hides the difference. A fresh guest for each revision keeps the panel present and compares access **before** a second event. Processes that retain their old groups cannot read the panel in either run.

The [touch experiment](evidence/touch.json) checks an existing owner, a provisioned owner, a separate account and ten look-alike devices. **Read-only access still exposes raw coordinates to background processes with the group.** The match is based on device properties and cannot prove physical identity. An [upstream automated review](https://github.com/omacom/omarchy/pull/26044#discussion_r5107702060) also flags potential interference with touch input. Our probes test ordinary read and write opens. They do not establish limits on every [device control operation](https://man7.org/linux/man-pages/man2/ioctl.2.html). This is an open risk assessment, with no retail vulnerability established.

## Can the desktop user keep raw panel access disabled?

In the [isolated reader experiment](docs/isolated.md), one unprivileged process reads a synthetic touchscreen and sends only four permitted action codes to a separate desktop process. The ordinary account cannot open the panel directly. All **16/16** horizontal gestures still work. Stopping the reader also stops dispatch, and the desktop exits normally. [The measurements](evidence/isolated.json) cover this test session only. A real deployment still needs lock, session switching and wake-up handling. This is a lab response to the [upstream review](https://github.com/omacom/omarchy/pull/26044#issuecomment-8250302055).

## If three fingers are already down, should a restart switch workspaces?

In the [session experiment](docs/lifecycle.md), continuing a swipe after reader startup changed workspace 1 to 2. Waiting for all old touches to lift suppressed the motion and preserved the next fresh gesture. The test also covers a planned lock, a second lock triggered separately, a lost observer and two successive accounts. [The report](evidence/session.json) records open panel descriptors and both workspace numbers at 27 checkpoints. A listener can react to a completed lock. A trusted pre-lock signal is still needed to stop before the transition.

## Follow-up fixes, Venus reproducibility and OTA hardening

Four additional ARM64 guest suites (CPU `llvmpipe`, no retail hardware) isolate downstream defects against `854aa42cf152` and validate three modular, zero-conflict patches bundled under [third_party/omarchy/](third_party/omarchy/README.md#proposed-follow-up-patches). Run `python3 verify.py --followup` offline to check all four reports and patch digests.

| Area | Patch / Tool | Evidence | Key A/B result |
| --- | --- | --- | --- |
| Sleep ordering, `SW_LID`, Venus gate | [proposed-sleep-wake-fixes.patch](third_party/omarchy/proposed-sleep-wake-fixes.patch) (6 files) | [sleep-ab.json](evidence/sleep-ab.json) | Frozen `power-profile.sh` stall (`3.07s`/`8.11s`) eliminated; `2049->2048` nudge restores simulated `hw_reg=2048`; DPMS-`Off` retries 3x with warning; `loa-venus` waits for delayed socket (`0.935s`) |
| Peripheral services audit | [proposed-peripheral-service-fixes.patch](third_party/omarchy/proposed-peripheral-service-fixes.patch) (10 files) | [peripherals.json](evidence/peripherals.json) | Fixes `wmtWifi` regular-file race, `bt-bridge` EOF spin (`407,274 -> 1` `select`) and pipe drop (`0 -> 259` B), `usb-gadget` persistence, `autorotate` UID discovery, OSK retry, Wi-Fi dispatcher and `ro,noload` |
| `virglrenderer-android` & opcode `39` | [followup.md](docs/followup.md) | [venus-repro.json](evidence/venus-repro.json) | Public NDK r28c cross-build matches official binary size (`2,854,936` B, `size_delta_bytes=0`); opcode `39` clears `VTEST_CLIENT_ERROR_COMMAND_ID` (`booted=true`), leaving CPU-proxy `drmPrimeFDToHandle` / `create_blob` limits |
| `liblp` / dirty-`ext4` / OTA hardening | [proposed-ota-hardening-fixes.patch](third_party/omarchy/proposed-ota-hardening-fixes.patch) (2 files) | [ota-hardening.json](evidence/ota-hardening.json) | Dirty `ext4 -o ro` fails (`32`) vs `-o ro,noload` (`0`); prunes stale `.ko` and refreshes manifest-tracked firmware while preserving Arch files; enforces `md_slots` bounds and backup metadata/geometry fallback |
| Native macOS `xnulinux` `6.18.71` & `VA_BITS_39` | [native-macos-and-subsystems.md](docs/native-macos-and-subsystems.md) | [xnulinux-618.json](evidence/xnulinux-618.json) | Zero-patch `fki.ko` (`20/20` + `9/9`) and `xnu.ko` (`kotest` `85/85`, clean `-ENOENT` load); `VA_BITS_39` loads silently then fails `fki_window_l1()` (`-95`); `xring_smmuv3.c` has `0` unguarded EL2 calls |
| Unified `virglrenderer` (`7b0f9d6ad3a8`) | [virglrenderer-7b0f9d6a-linux-opcode39.patch](third_party/virglrenderer/virglrenderer-7b0f9d6a-linux-opcode39.patch) (4 files) | [unified-virgl.json](evidence/unified-virgl.json) | `0001` + `0002` + rebased opcode `39` build reproducibly (`process` worker); same binaries pass `xnudrmd` `test-virgl` (`rc=0`) and match Hyprland `0.57.2` opcode-`39` parity |
| PureDarwin XNU `25.5.0` EL1 SMP & `test-virgl` `15/15` | [native-macos-and-subsystems.md](docs/native-macos-and-subsystems.md) | [puredarwin-el1.json](evidence/puredarwin-el1.json) | Open-source `kc-free.bin` boots natively at EL1 (`cpus=2`, `cpu 1 online`, `0` panics with `CONFIG_ARM64_PAN=y`, clean `stop_run=1`); `VA_BITS_39` rejected (`-95`); `test-virgl` passes `15/15` with `lvp_icd.json` + `RLIMIT_NOFILE=16384` |
| PureDarwin `v2026.12.1` userland & `PREEMPT` A/B | [native-macos-and-subsystems.md](docs/native-macos-and-subsystems.md) | [puredarwin-userland.json](evidence/puredarwin-userland.json) | `CONFIG_PREEMPT_NONE` triggers `fault.c:620` (`ESR=0x9600004f`); flipping to `CONFIG_PREEMPT=y` (`PREEMPT_COUNT=y`) boots both single-user (`-s`) and multi-user (`launchd`→`getty`→`zsh`→`halt`) cleanly at EL1 (`cpus=2`, `0` Oops, `0` panics, `rmmod` `0`) |

See [followup.md](docs/followup.md), [native-macos-and-subsystems.md](docs/native-macos-and-subsystems.md) and [retail-runbook.md](docs/retail-runbook.md) with [scripts/yingtian-collect-summary.sh](scripts/yingtian-collect-summary.sh) for read-only retail validation.

## Other findings

| Question | Measured outcome |
| --- | --- |
| [Does first boot need a VT?](evidence/firstboot.json) | With the tested tty1 settings and no virtual terminal, systemd stopped the pending unit at `208/STDIN`. greetd exited with 0 without reaching the marker. Both markers ran with VT support. |
| [Will a nested desktop work?](evidence/bridge.json) | An ordinary Wayland surface displayed the test color and received 1–4 simultaneous contacts. A second Hyprland accepted a connection, but its test color never appeared on the outer display. |
| [Can a compositor plugin handle the gestures?](evidence/plugin.json) | Hyprgrass handled 16/16 without the evdev helper. Hyprland exited with **139** in both plugin runs, including the one without bindings. This remains a failed experiment. |

Panel drivers, XRING graphics, real orientation sensors, tablet sleep, power consumption, drawing quality and the retail boot path need hardware. See [methods and limitations](docs/vm.md) and [how other open-source projects informed the tests](docs/references.md).

Already have a Linux session on the tablet? The optional [read-only session check](docs/session.md) reports matching device counts without opening input event devices.

## Provenance

Bundled Omarchy material retains its [original license](third_party/omarchy/LICENSE). [Fixture provenance](third_party/omarchy/README.md) lists exact revisions. The large downloads, local test logs and VM disks stay in `.work/` and are excluded from Git.

The [Hyprland lock notification XML](third_party/hyprland-protocols/hyprland-lock-notify-v1.xml) retains its BSD 3-Clause notice. Its [source revision and digest](third_party/hyprland-protocols/source.json) are pinned separately.

Files in [milin_wire](continuity/milin_wire/) carry `GPL-3.0-only` notices. The marked files in [reims](continuity/reims/), [window](continuity/window/) and [ipc](continuity/ipc/) carry `GPL-3.0-or-later` notices. See the [GPL version 3 text](idroid/phase2/LICENSE) and the individual file headers. Upstream graphics libraries, OS images and signing material stay outside the repository.
