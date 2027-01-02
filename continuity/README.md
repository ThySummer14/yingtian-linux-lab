# Graphics, desktop recovery and return to Android

[中文说明](README.zh-CN.md) · [Deployment assistant](../deploy/README.md) · [Retail checklist](../docs/retail-runbook.md)

The goal is to keep HyperOS and existing artwork, use Linux for development and explore iPadOS or macOS through iDroid. The v0.2.0 assistant includes the GPU, MilinOS, log and Android return checks. This directory retains the native probes and the [graphics experiments](reims/composition.zh-CN.md). All local device experiments used virtual machines and emulators. No retail tablet or Apple OS boot was tested.

From the repository root, run `python3 -B -m continuity` to verify saved observations or `python3 -B -m continuity --demo` to review an example. Both work offline on Python 3.9 or later.

## Independent boot

[Boot checklist and next steps](../docs/boot-next.zh-CN.md) covers both [firmware boot](boot/README.zh-CN.md) and the [stock kernel on virtual UFS](ufs/README.zh-CN.md). See the [O3 driver builds](bringup/README.zh-CN.md) and [EFI probe handoff](handoff/README.zh-CN.md) for the remaining hardware gaps.

## Inspect the display

Run `python3 -B -m deploy.lab.display --output .work/display.html` to create a standalone page, then open the file in a browser. It visualizes [Metal to Android window delivery](window/README.zh-CN.md), [panel size selection](panel_size/README.zh-CN.md) and a [Portal GNOME pen trace](portal_orientation/README.zh-CN.md). In the rotation section, switch between the original app and the [two-process experiment](ipc/README.zh-CN.md). The page redraws the reference shapes and point positions. The [cursor timing](timing/README.zh-CN.md) and [transient memory](transient/README.zh-CN.md) experiments use synthetic inputs and software drivers.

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

A [separate memory experiment](heap/README.md) compares the official release with the proposed Private texture handling in [#5409](https://github.com/tiann/iDroid/pull/5409). The proposed code selected separate backing in two cases where the official size query refused the texture. That test stops at the decision. A [follow-up using software Vulkan](allocation/README.md) also allocated images and read back 2,457,600 pixels across 24 completed runs. Twelve other runs stopped at the size check. The injected conditions do not establish a tablet UI fix. In a [separate IOSurface test](order/README.md), reading before the producer wrote back still returned the previous frame.

### Linux display checks

- For upload failures, check the [per-resource memory masks](maskprobe/README.zh-CN.md). Two types had the desired property but only one was allowed in all seven simulated resource cases. [MaliBridge](memory_types/README.zh-CN.md) exposes a different table to its clients.
- For import failures, confirm the fallback is active and the handle valid. All 168 calls using an extension flag as the EGL target failed. The [paired native buffer calls](native_buffer/README.zh-CN.md) passed with a known valid object.
- For pen drift, compare a blank canvas opened in portrait with the same canvas rotated from landscape. Tap four corners, the center and the midpoints of two edges. Keep the application, scale and input method fixed and record the first mark separately.

[Bootloader and firmware checks](uefi/README.zh-CN.md) separate a console-only EFI app from three Linux boots to PID 1. All five runs target QEMU virt.

## On a tablet

1. Make a [read-only scan](../deploy/README.md#on-a-tablet) with an authorized device and save the report privately. Inspect that file offline with `python3 -B -m continuity --scan before/device.json`. If the bootloader is locked, the HXNU prerelease does not meet its own prerequisites.
2. Export a disposable drawing. Back it up to a separate device, restore a test copy and open it. Private app state is outside the export.
3. Use `python3 -B -m continuity.vulkan --device` for an authorized yingtian or `--vkjson .work/vkjson.json` for an existing Android Vulkan report. The device option reads through ADB and keeps the raw report in memory. The [public XRING report](https://github.com/tiann/iDroid/issues/5241) had 79 readings consistent with the examined requirements and three conflicts. A [native probe](features/README.zh-CN.md) checks those three features separately. The system driver may differ from the app's selected driver.
4. Start a development session with `tmux new -s code`. If the terminal exits and Linux is still running, retry from foot with `tmux attach -t code`. Save and back up before switching systems.
5. Return to Android, unlock the main account, then run `python3 -B -m continuity.android`. The optional `--export` and `--backup` arguments compare the exported files with the computer backup. Manually test pen pressure and layers.

Keep raw logs and backups private. Source pins and normalized records are in this directory. Detailed reproduction notes are available in the linked experiment guides.
