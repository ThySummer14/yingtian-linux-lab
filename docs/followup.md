# Follow-up fixes, Venus reproducibility and OTA hardening

[中文说明](followup.zh-CN.md) · [Graphics and wake-up](gpu-power.md) · [Retail runbook](retail-runbook.md) · [References](references.md) · [Evidence](../evidence/)

After the baseline graphics and suspend experiments, four follow-up suites ran on the same networkless ARM64 macOS host (HVF, QEMU 11.2.0) with Linux `6.18.71` temporary guests and CPU `llvmpipe`. Together they isolate concrete failure modes in Omarchy `854aa42cf152c425b29e6eb726f00012027e9c99`, validate three modular zero-conflict patches, reproduce the `virglrenderer-android` binary from public sources, and harden Android `super` / `ext4` OTA handling.

**Retail hardware remains untested.** These runs verify software orchestration, protocol behavior, cross-compilation reproducibility and kernel filesystem mechanics against synthetic devices. They do not establish Mali-G2-Ultra-NX rendering performance, physical backlight recovery, USB-C DP-out or overnight battery drain on a retail `yingtian` tablet.

## Offline verification

From the repository root with Python 3.9+ (no VM required):

```sh
python3 verify.py --followup
python3 -m unittest discover -s tests -v
```

`verify.py --followup` checks the pinned patch and collector digests in [followup.json](../third_party/omarchy/followup.json) and validates all four redacted reports strictly against expected A/B outcomes.

## 1. Sleep/wake ordering, `SW_LID`, and `loa-venus.service`

Report: [sleep-ab.json](../evidence/sleep-ab.json) · Patch: [proposed-sleep-wake-fixes.patch](../third_party/omarchy/proposed-sleep-wake-fixes.patch) (6 files, 7,130 bytes)

| Check | Unpatched (`854aa42`) | Patched (`proposed-sleep-wake-fixes.patch`) |
| --- | --- | --- |
| `power-profile.sh` while `user.slice` is frozen | 2 concurrent calls stalled (`3.07s` / `8.11s`) | Early return (`0.01s`) + 1 post-DPMS-`On` apply (`0.12s`) |
| Simulated KTZ8866B backlight zeroed on DPMS `On` without watcher | `sysfs=2048`, `hw_reg=0` (black-screen bug) | `2049 -> 2048` nudge restores `hw_reg=2048` |
| DPMS stuck `Off` after resume | 1 `dpms on` call, no stderr warning | 3 `dpms on` retries + stderr warning |
| `tp_debug/switch_state` delayed `6.5s` | `backlight-watch.py` times out at `5s` | `timeout=12` completes (`6.53s`), writes `tp-suspend-off` |
| `Xiaomi_Touch_Input_0` absent | Silent `exit 0` | `exit 0` with stderr warning (`10.47s`) |
| `loa-venus.service` startup | No `Before=loa-desktop.service`, no socket gate | Cleans stale file, waits for delayed socket (`0.935s`), `ActiveState=active` |

Additional unpatched behavioral baselines in `sleep-ab.json`:

- **`SW_LID=1` -> `s2idle` -> `autorotate`**: Default udev tagged the synthetic `xiaomi-hall` device and `systemd-logind` watched it. Closing the lid triggered real `s2idle` with PL031 RTC wake; frame 0 and frame 1 rendered visibly with `down`/`up` taps, and `autorotate.py` survived sleep to rotate back to transform `0` and relock on `tablet_mode=0`.
- **Venus server crash recovery**: Killing the render server (`-9`) killed existing clients (`-6` while awake, `-13` across `s2idle`). After restarting the server, Hyprland remained alive and a **new** window displayed two changing frames and received taps normally.

## 2. Peripheral services audit and A/B verification

Report: [peripherals.json](../evidence/peripherals.json) · Patch: [proposed-peripheral-service-fixes.patch](../third_party/omarchy/proposed-peripheral-service-fixes.patch) (10 files, 17,037 bytes, zero file overlap with patch 1)

| Subsystem | Unpatched (`854aa42`) | Patched (stacked `1+2`) |
| --- | --- | --- |
| `loa-mtk-uart` boot race | Started before `loa-modules` finished; turned `/dev/wmtWifi` into regular file containing `"1"` | Waits for `loa-modules`, rejects missing chardev; writes `"1"` when chardev exists |
| `bt-bridge.py` EOF spin | Did not exit on EOF (`407,274` `select` calls in `0.357s`, `exit 0`) | Exits `1` immediately (`1` `select` call) with EOF message |
| `bt-bridge.py` backpressure | Dropped packet when pipe full (`filler_bytes=180224`, `received_len=0`) | Bounded `write_all` delivers all `259` bytes with zero write errors |
| `bt-bridge.py` `SIGTERM` while waiting | Terminated with `-15` | Clean handler exit `0` |
| `usb-gadget` & `i2c` udev | Installer skipped `enable` and `i2c` udev reload; helper only ran `start` | Installer enables gated service and triggers `i2c` udev; helper runs `start` then `enable` |
| `autorotate.py` non-1000 UID / freeze | Failed to connect without UID 1000 (`final_transform=0`), dropped socket on `EAGAIN` | Discovers `/run/user/*/hypr/*/.socket.sock` (`final_transform=1`), preserves socket on `EAGAIN`, skips while frozen |
| OSK supervisor & toggle | Stopped after 1 attempt (`active=false`); toggle failed on first `SetVisible` (`1` call) | Bounded retry succeeds on attempt 2; toggle retries `4` times to `OK` |
| Wi-Fi power-save & `ext4` mount | No NetworkManager dispatcher; `import-vendor.sh` used `-o ro` | Adds `90-xring-wifi-powersave` (`dev wlan0 set power_save off`); uses `-o ro,noload` |

Both patched runs pass upstream `test/shell.d/android-tablet-services-test.sh` (29 lines).

## 3. WSI root cause, `virglrenderer-android` reproducibility and opcode `39`

Report: [venus-repro.json](../evidence/venus-repro.json)

### Reproducing `virglrenderer-android` from public sources

Built inside the ARM64 Arch guest from `omacom/omarchy-pkgs` `80a2e27da5f64311fdc5c251ab5d399f621395a2` with pinned `android-ndk-r28c` sysroot headers/archives and Arch `clang 23.1.7` / `LLD 23.1.7` (`6.12s` compile):

- **Size**: `2,854,936` bytes vs official cached `2,854,936` bytes (**`size_delta_bytes=0`**).
- **ABI / ELF**: Identical `/system/bin/bootstrap/linker64` interpreter, identical `DT_NEEDED` (`liblog.so`, `libdl.so`, `libc.so`, zero glibc dependency), identical `16384`-byte `PT_LOAD` alignment, and identical feature strings (`VIRUAISOR`, `virgl_renderer_resource_import_blob`, `VTEST_CLIENT_ERROR_COMMAND_ID`).
- **SHA-256 delta**: Not byte-identical (`83214faaf1c3...` vs `ab2be5354c4b...`); `.comment` shows `clang 23.1.7` / `LLD 23.1.7` vs `23.1.5` from rolling Arch toolchain updates.

A native Linux glibc variant (`virgl_test_server_linux_op39`, `149,384` bytes, `7.54s`) was also built by applying only the five Linux-compatible hunks for `VCMD_RESOURCE_IMPORT_BLOB` (opcode `39`).

### Compositor and WSI isolation

| Probe | Stock Linux `virglrenderer 1.3.0-2` | Opcode `39` Linux server |
| --- | --- | --- |
| Hyprland + `mesa-venus-android` + `LIBGL_ALWAYS_SOFTWARE=1` | `booted=false`, `exit=134`, `VTEST_CLIENT_ERROR_COMMAND_ID` | **`booted=true`**, `vtest_command_id_error=false`; CPU proxy still hits `drmPrimeFDToHandle` (`grim_bytes=0`) |
| Hyprland without `LIBGL_ALWAYS_SOFTWARE=1` | Not tested | `booted=false`, `exit=134` (Zink rejects CPU `llvmpipe`) |
| Pure Vulkan Venus WSI probe | `exit=20`, `wl_error2=22` | `exit=20`, `wl_error2=22` (not caused by missing opcode `39`) |
| Zink + Venus default / `norp` | `exit=-6` (`create_blob` error) | `exit=-6` (`create_blob` error) |
| Zink + Venus `MESA_VK_WSI_DEBUG=sw` | `exit=0` | `exit=0` |

Opcode `39` directly eliminates `VTEST_CLIENT_ERROR_COMMAND_ID` and lets Hyprland initialize `wayland-1`. The remaining `drmPrimeFDToHandle`, `create_blob` and pure-Vulkan `create_immed(XR24, 0)` failures persist on the CPU `llvmpipe` proxy independently of opcode `39`.

### Venus/Zink vs PanVK v15 outlook

- **Short term**: Venus/Zink remains the primary desktop path for Omarchy `#22206`, supported by reproducible `virglrenderer-android` builds.
- **Experimental per-app option**: Community PanVK v15 (`freefrank/mali-g2-panvk` Preview 5, targeting `/dev/mali0` kbase `r56p0`) avoids Bionic vtest IPC and opcode `39` forks, but remains preview-grade and is unvalidated as the sole Hyprland system driver.
- **Upstream Mesa PanVK**: Does not support Valhall v15 (`mali_kbase`) in this snapshot.

## 4. `liblp` / dirty-`ext4` / HyperOS OTA hardening

Report: [ota-hardening.json](../evidence/ota-hardening.json) · Patch: [proposed-ota-hardening-fixes.patch](../third_party/omarchy/proposed-ota-hardening-fixes.patch) (2 files, 6,959 bytes, zero hunk overlap with patches 1 and 2)

Tested with a real 64 MiB binary Android `liblp` `super.img` (primary/backup geometry, `_a`/`_b` slots, dirty-journal `ext4` partitions via `debugfs`) on guest kernel `6.18.71`:

| Check | Unpatched | Stacked `1+2+3` |
| --- | --- | --- |
| Cold boot `slot _a` (`6.18.21-k1`) | `exit 0`, `nvdata` read-only, `16k-mode` excluded | `exit 0`, keeps `vendor-imported` = `$K`, writes `vendor-imported-meta` + `vendor-firmware.manifest` |
| Dirty-journal `vendor_b` read-only mount | `-o ro` fails (`exit 32`) | `-o ro,noload` succeeds (`exit 0`) |
| Same-kernel OTA (`6.18.21-k1`, `_a -> _b`) | Stale `KO_V1` retained | Updates to `KO_V2`, prunes removed `.ko`, updates `FW_V2`, preserves Arch `ARCH_ORIG` |
| New-kernel OTA (`6.18.22-k2`, `_a -> _b`) | `cp -an` retains stale `FW_V1` | Updates to `FW_V2`, preserves Arch `ARCH_ORIG` |
| Repeat boot on same kernel + slot | Re-checks marker only | Idempotent skip (`exit 0`) |
| `loa-lpmap.py` `md_slots=1` query `_b` | Out-of-bounds read returned `rc=0` | Enforces bounds (`rc=1`) |
| `loa-lpmap.py` corrupt primary metadata / geometry | Hard failure (`rc=1`) | Falls back to backup metadata and backup geometry (`rc=0`) |

All three stacked patches pass `test/shell.d/android-tablet-services-test.sh` (29 lines).

## Checking the patches against `854aa42`

To verify clean application in a disposable copy without modifying an Omarchy checkout:

```sh
git -C /path/to/omarchy archive 854aa42cf152c425b29e6eb726f00012027e9c99 | tar -x -C /tmp/omarchy-check
cd /tmp/omarchy-check
git apply --check /path/to/yingtian-linux-lab/third_party/omarchy/proposed-sleep-wake-fixes.patch
git apply /path/to/yingtian-linux-lab/third_party/omarchy/proposed-sleep-wake-fixes.patch
git apply /path/to/yingtian-linux-lab/third_party/omarchy/proposed-peripheral-service-fixes.patch
git apply /path/to/yingtian-linux-lab/third_party/omarchy/proposed-ota-hardening-fixes.patch
```

Remove `/tmp/omarchy-check` when finished.

## Next step

Hardware gaps require a retail tablet running the [read-only test runbook](retail-runbook.md) and [yingtian-collect-summary.sh](../scripts/yingtian-collect-summary.sh).
