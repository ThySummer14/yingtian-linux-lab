# Reading the evidence

The JSON files are measurements from disposable ARM64 guests. They contain synthetic device classifications and account roles. They omit host paths, account names, event numbers, boot IDs, full logs and screenshots. The verifier compares each observation with explicit expectations. It does not take an `expected` field in a report as proof.

| File | What to compare |
| --- | --- |
| [firstboot.json](firstboot.json) | Under `phases` compare `novt` and `vt`. The pending owner unit must reach its marker only when tty1 exists. The greeter's marker matters even if its launcher returned zero. |
| [touch.json](touch.json) | `baseline`, `devices` and `refresh` correspond to the Android branch, #26041 and #26044. Read `actions` as step, visible workspace and workspace containing the test terminal. |
| [live.json](live.json) | Compare `liveold` and `livenew` under `stages → registered → users → existing`, then look at `after-change`. The earlier version needs the extra device event. |
| [bridge.json](bridge.json) | A visible surface and four counts are the outer positive control. The two inner desktops both accepted clients without presenting the color. |
| [isolated.json](isolated.json) | The dedicated reader gets the only direct read grant. The desktop receives four kinds of actions. The final swipe happens after EOF and leaves both workspace numbers unchanged. |
| [plugin.json](plugin.json) | Both `unbound` and `plugin` load Hyprgrass. Only the second registers gestures. A shutdown status of 139 is a failure. |

## Follow-up A/B, reproducibility and OTA reports

Run `python3 verify.py --followup` to validate these four normalized reports and the pinned digests in [followup.json](../third_party/omarchy/followup.json). See [docs/followup.md](../docs/followup.md) for context and limits.

| File | What to compare |
| --- | --- |
| [sleep-ab.json](sleep-ab.json) | Compare `unpatched` and `patched` for frozen `power-profile.sh` stalls, simulated KTZ8866B `hw_register_final`, DPMS-`Off` retries, `6.5s` delayed switch timeouts and `thp-wake.sh` warnings, plus `sw_lid`, `venus_crash` and `verify_kit`. |
| [peripherals.json](peripherals.json) | Compare `unpatched` and `patched` across `loa-mtk-uart`, `bt-bridge`, `usb-gadget`, `autorotate`, OSK supervisor/toggle, Wi-Fi power-save dispatcher and `import-vendor.sh` `ro,noload`. |
| [venus-repro.json](venus-repro.json) | Records the `wsi_deep` probes, reproducible `virglrenderer-android` build (`size_delta_bytes=0`), and Hyprland-on-Venus with stock `1.3.0-2` vs opcode-`39` server. |
| [ota-hardening.json](ota-hardening.json) | Compares dirty-journal `ext4` mounts, same-kernel and new-kernel HyperOS slot swaps, idempotent repeat boot and `loa-lpmap.py` bounds/backup fallbacks. |
| [xnulinux-618.json](xnulinux-618.json) | Records zero-patch `fki.ko` (`20/20` + `9/9`) and `xnu.ko` (`kotest` `85/85`) builds on ARM64 Linux `6.18.71`, the `VA_BITS_39` negative control (`fki_window_l1 -> -95`), and `MiCode` `xring_smmu_o3`/`dpu_smmu` EL1 `nvhe` audit counts. |
| [unified-virgl.json](unified-virgl.json) | Records the reproducible `virglrenderer` `7b0f9d6ad3a8` + `0001` + `0002` + rebased opcode-`39` build, `xnudrmd` `test-virgl`, and Hyprland `0.57.2` parity using the same exported binaries. |
| [puredarwin-el1.json](puredarwin-el1.json) | Records the open-source PureDarwin `kc-free.bin` EL1 boot, `CONFIG_ARM64_PAN` A/B (`pcb.c:533` eliminated), `cpus=2` SMP with `stop_run=1`, real `xnu.ko` `VA_BITS_39` rejection (`-95`), `test-virgl` `15/15` (`lvp_icd.json` + `RLIMIT_NOFILE=16384`), 3 hosted tool builds, and the 4-module `MiCode` pKVM audit. |
| [puredarwin-userland.json](puredarwin-userland.json) | Records `PureDarwin/PureDarwin` `v2026.12.1` HFS+ `pd.img` build (`uid=0` catalog patch, 3 unsigned ICU dylibs re-signed), the `CONFIG_PREEMPT_NONE` `ESR=0x9600004f` negative control, `CONFIG_PREEMPT=y` kernel build, and clean single-user (`-s`) + multi-user (`launchd`→`getty`→`zsh`→`halt`) EL1 boots (`0` Oops, `0` panics). |

## Additional regression check

Separately from the compact VM harness, an expanded ARM64 guest with Quickshell and a Debian 6.12.117 bootstrap kernel ran Omarchy's [test/all](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/test/all) on all three revisions. This is a historical cross-check. The compact harness reruns the focused tablet suite and the experiments above.

All three passed 155 CLI checks. The per-file exit statuses of the 320 shell test files were identical. Ten files included skips. Two failed on every revision, `provision-owner-keyboard-test.sh` and `xbox-controllers-install-test.sh`. Some guests logged output-disk read errors during poweroff after the test result had been written. The archives were readable and all 320 statuses were present. The full suite was not green.

## Limits

The labs do not test booting on an XRING SoC. They omit the vendor display and input stack, a full installer, the real account login flow, physical sensors, and an actual tablet. Keep results from a physical device separate from these fixtures. A different result after changing the kernel, compositor or virtual GPU is useful evidence. Keep the revision, the test procedure and the original measurement together.
