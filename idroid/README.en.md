# iDroid on the Xiaomi Pad 9 Pro Max

[中文](README.md) · [100-repository survey](survey/README.md) · [GPU guide](phase2/README.md) · [Full results](phase2/RESULTS.md) · [Reproduction notes](phase2/REPRODUCE.md) · [Patches](phase2/patches/README.md)

**Start with Auto.** At the pinned revisions, a fresh O3 configuration tries the system Vulkan driver first. The automatic check stops at a working graphics host. It cannot tell which driver will deliver the smoothest desktop. Turnip targets Adreno. PanVK is an experimental alternative whose availability depends on the package and the Mali kernel interface.

This is an independent, firmware-free experiment on an Apple Silicon Mac mini. We compared [tiann/iDroid v0.15.1](https://github.com/tiann/iDroid/tree/666fa2a1caaedbe0404ad2f207abed73b1f880b3) with [TeslaZY’s tablet branch](https://github.com/TeslaZY/iDroid/tree/31e3dabffc3c66d01e780ddb2f755d787cf554b0). The device names `yingtian` and `M367FC` are inputs to the Java tests. **No physical tablet or Apple guest OS participated.**

iDroid runs inside Android. Its [architecture](https://github.com/tiann/iDroid/blob/666fa2a1caaedbe0404ad2f207abed73b1f880b3/README.md#L92-L106) runs ARM64 user processes and handles their XNU requests in `ikernel`. On supported GPUs the graphics stack translates Metal to Vulkan. Our AOSP emulators and QEMU guests tested individual components. Their results cannot establish the frame rate or power use on retail hardware.

## Reproduce without a device

Run from the repository root. The first four commands work offline with Python 3.9+ and the standard library. The last one needs a JDK. We used JDK 21.

```sh
python3 -B idroid/verify.py
python3 -B idroid/survey/verify.py
python3 -B idroid/phase2/verify.py
python3 -B idroid/phase2/frame_check.py --demo
python3 -B idroid/phase2/replay_matrix.py
```

The three verifiers cross-check stored evidence, including known failures. The Java replay compiles extracted source methods and compares their output, line by line, with the full Android application classes. For two newly fetched source trees, run the optional extraction check from the repository root.

```sh
cd idroid
python3 -B experiments/sources.py --fetch base t15
python3 -B phase2/replay_matrix.py --check-sources
```

## What the results cover

- [Eight source snapshots](evidence/matrix.csv), 30 release tags and eight independent upstream pull requests were screened first. The next stage pinned two revisions, compared [169 changed paths](phase2/reports/snapshots.json) and replayed the graphics patch series.
- The same [Java harness](phase2/DriverMatrix.java) produced 2,880 cases per branch. Driver order matched for every pair. The tablet branch preferred the Reader presentation path in 1,008 cases involving macOS, the full graphics path and the system driver. Reader is a way of delivering frames to the display.
- The [official APK](phase2/reports/apk.json) reached its device check in isolated AOSP emulators. Both the [macOS](phase2/screens/mac-host-8192.png) and [iPadOS](phase2/screens/pad-host-8192.png) checks accepted Host and Lavapipe. SwiftShader missed the required capabilities. CPU-based Lavapipe passing this check is a useful warning against reading it as a speed test.
- [Two translator tests](phase2/reports/shader-candidate-t15.json) recovered with a candidate patch. The original golden comparison still fails. A direct comparison of 80,070 public fixture cells per branch found zero changes from the candidate. The pre-existing 2,723 differences were confined to two profiles, neither of which models O3. See [official](phase2/reports/shader-outputs-base.json) and [tablet](phase2/reports/shader-outputs-t15.json) results. Other unresolved results include six Android graphics tests per branch at 8 GiB and intermittent `fileporttest` failures. See the [first run](phase2/reports/gki-combined.json) and [repeat](phase2/reports/gki-repeat.json) separately.
- The [offline viewer](phase2/iDroid-GPU.html) is in Chinese. Save the file and open it locally. For machine-readable summaries use [report_zip.py](phase2/report_zip.py), [diagnose.py](phase2/diagnose.py), [vk_report.py](phase2/vk_report.py) or [frame_check.py](phase2/frame_check.py) with `--json`. Keep unredacted device exports outside Git.

No APK, firmware, private logs, SDKs or signing material are included. The proposed source changes are experimental. They have not been submitted upstream. Code added under `idroid/` is available under [GPL-3.0-or-later](phase2/LICENSE). See [source credits](phase2/vendor/README.md) and [patch provenance](phase2/patches/README.md). Other parts of the repository keep their existing terms.
