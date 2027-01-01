# Yingtian Linux Lab

[中文说明](README.zh-CN.md) · [Deployment assistant](deploy/README.md) · [iDroid lab](idroid/README.en.md) · [Graphics and wake-up](docs/gpu-power.md) · [Follow-up fixes](docs/followup.md) · [Retail runbook](docs/retail-runbook.md) · [Rebuild the guests](docs/vm.md) · [Source notes](docs/references.md) · [Measurements](evidence/)

**Can a normal user tap a window yet lose three-finger gestures?** Yes, in this ARM64 guest. The compositor can send touch events to a window even when a separate gesture service cannot open the touch device. Here you can replay that distinction and test two proposed fixes.

This is an independent lab for the Xiaomi Pad 9 Pro Max (`yingtian`) work in [Omarchy #22206](https://github.com/omacom/omarchy/pull/22206). The hardware here is QEMU `virt` with a synthetic panel. **Retail hardware remains untested.** This repository provides no firmware, bootable tablet image, system installer or unlock method.

## Try the deployment assistant

[Prepare Linux, macOS or iPadOS](deploy/README.md) from a Mac or Linux computer. You can preview the workflow offline, scan a connected device, preserve exported artwork and check pinned software. With explicit confirmation the tool can perform a first installation of one of two Android applications. Full OS deployment and switching require separate work on the device.

From the repository root, run the following command with Python 3.9+ and open `预览.html` in the new directory. On macOS, `启动.command` starts the Chinese terminal guide.

```sh
python3 -m deploy make-kit --dest Yingtian-0.1.0
```

The [emulator evidence and reproduction guide](deploy/lab/README.md) distinguish application checks, userspace tests, pixel readback and QEMU sleep observations from XRING hardware support.

## Switching from Android and closing the lid

The [BoomJY v1.1.4 and Omarchy comparison](comparison/README.md) covers Android handoff, graphics startup, sleep, game exit, pen and touchpad input. In the ARM64 fixture the backlight went dark while the kernel stayed awake. A desktop launcher also returned success after its compositor aborted. The tests check the resulting system state and visible frames independently.

Run `python3 comparison/verify.py` offline to check the [reports](comparison/results/). A separate [read-only tool](comparison/witness.py) can compare observations inside an existing tablet Linux session.

## Try it offline

On Linux or macOS with Python 3.9 or later, use a normal account. The quick checks use the standard library and bundled source snapshots. They do not read your input devices or send desktop commands.

```sh
git clone https://github.com/ThySummer14/yingtian-linux-lab.git
cd yingtian-linux-lab
python3 replay.py
python3 verify.py
python3 -m unittest discover -s tests
```

- `replay.py` runs selected functions from two pinned gesture helpers with synthetic frames. Expect **16 dispatches, 16 no-action cases and 16 restart comparisons**. Only the patched helper discovers a read-only device.
- `verify.py` checks the saved VM measurements, including two known failures. It does not boot a VM. The tests alter copies of the reports to make sure a missing control or a wrong result is caught.
- [Run the VM experiments](docs/vm.md) to generate new evidence on a supported ARM64 host.

## How does iDroid select a GPU driver?

The [iDroid lab](idroid/README.en.md) compares the official release with TeslaZY’s tablet branch. On a fresh O3 configuration both try the system Vulkan driver first. The Java replay covers 2,880 scenarios per branch, including the cases where the tablet branch prefers the Reader display path. The emulators reached the device checks only. We have no retail tablet frame rates.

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
