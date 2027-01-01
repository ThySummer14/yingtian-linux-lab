# Graphics, desktop recovery and return to Android

[中文说明](README.zh-CN.md) · [Deployment assistant](../deploy/README.md) · [Retail checklist](../docs/retail-runbook.md)

The goal is to keep HyperOS and existing artwork, use Linux for development and explore iPadOS or macOS through iDroid. This directory contains research tools separate from portable assistant v0.1.1. All local device experiments used virtual machines and emulators. No retail tablet or Apple OS boot was tested.

From the repository root, run `python3 -B -m continuity` to verify saved observations or `python3 -B -m continuity --demo` to review an example. Both work offline on Python 3.9 or later.

## Findings

| Question | What the trials establish | What still needs a tablet |
| --- | --- | --- |
| Does the editor survive sleep? | [Two ARM64 desktops](desktop.md) completed 12 editing cycles and two more after reconnecting. All 24 locked input attempts left Vim unchanged. Dropping the graphics proxy stopped Alacritty, but foot could reattach to the original Vim process in tmux. | Lid wake, GPU acceleration, battery use and Android integration |
| Is Android ready again? | [The return check](android.zh-CN.md) rejected a sleeping guest whose services were still running and detected a one-byte change to an export. Files matched after wake and after reboot. | Pen input, layers, brushes and opening real projects in the original app |
| Can HXNU boot? | [The January prerelease](https://github.com/oosexgang/hxnu-mainline-kernel/releases/tag/gsi-27.2-20270101) requires an unlocked bootloader. The [pinned sources](port/README.zh-CN.md) expect a 4 KiB host page and the direct Mali path uses JM, whereas Xiaomi's code uses CSF. | Actual page size, boot environment, display and peripherals |
| Does Vulkan work in isolation? | The original service failed before drawing. [Separate replays](graphics/README.zh-CN.md) verified full-size images, small updates, rounded alpha masks and retained content in 120 positive batches. The checks detected 120 deliberate mismatches or incomparable results. | Device allocation, synchronization, physical display and real app workloads |
| Can two projects communicate? | [An experimental adapter](reims/README.zh-CN.md) used the iDroid v0.15.2 ARM64 library for fills, textures, render clears and sequential clients. Host graphics and lavapipe worked on both page sizes. SwiftShader failed the library's feature check on both. | Apple clients, real memory layouts, XRING driver behavior and sustained performance |

The [HXNU GSI](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/doc/gsi/gsi.md#L1-L10) runs XNU as a process on the device's Linux kernel. The Android iDroid app has a separate implementation. None of our experimental adapters are intended for installation.

The [display selection study](route/README.zh-CN.md) checks 336 combinations of real Java and C++ option logic. Official v0.15.2 defaults to automatic selection. [Proposal #6338](https://github.com/tiann/iDroid/pull/6338) and the pinned tablet fork prefer AImageReader for macOS on the matching tablet with a full native system-driver result. Actual frame delivery still needs device testing.

A [separate memory experiment](heap/README.md) compares the official release with the proposed Private texture handling in [#5409](https://github.com/tiann/iDroid/pull/5409). The proposed code selected separate backing in two cases where the official size query refused the texture. The test stops at that decision. It does not allocate real GPU memory or verify an improvement in the UI.

## On a tablet

1. Make a [read-only scan](../deploy/README.md#on-a-tablet) with an authorized device and save the report privately. Inspect that file offline with `python3 -B -m continuity --scan before/device.json`. If the bootloader is locked, the HXNU prerelease does not meet its own prerequisites.
2. Export a disposable drawing. Back it up to a separate device, restore a test copy and open it. Private app state is outside the export.
3. Use `python3 -B -m continuity.vulkan --device` for an authorized yingtian or `--vkjson .work/vkjson.json` for an existing Android Vulkan report. The device option reads through ADB and keeps the raw report in memory. The [public XRING report](https://github.com/tiann/iDroid/issues/5241) had 79 readings consistent with the examined requirements and three conflicts. A [native probe](features/README.zh-CN.md) checks those three features separately. The system driver may differ from the app's selected driver.
4. Start a development session with `tmux new -s code`. If the terminal exits and Linux is still running, retry from foot with `tmux attach -t code`. Save and back up before switching systems.
5. Return to Android, unlock the main account, then run `python3 -B -m continuity.android`. The optional `--export` and `--backup` arguments compare the exported files with the computer backup. Manually test pen pressure and layers.

Keep raw logs and backups private. Source pins and normalized records are in this directory. Detailed reproduction notes are available in the linked experiment guides.
