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

## Additional regression check

Separately from the compact VM harness, an expanded ARM64 guest with Quickshell and a Debian 6.12.117 bootstrap kernel ran Omarchy's [test/all](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/test/all) on all three revisions. This is a historical cross-check. The compact harness reruns the focused tablet suite and the experiments above.

All three passed 155 CLI checks. The per-file exit statuses of the 320 shell test files were identical. Ten files included skips. Two failed on every revision, `provision-owner-keyboard-test.sh` and `xbox-controllers-install-test.sh`. Some guests logged output-disk read errors during poweroff after the test result had been written. The archives were readable and all 320 statuses were present. The full suite was not green.

## Limits

The labs do not test booting on an XRING SoC. They omit the vendor display and input stack, a full installer, the real account login flow, physical sensors, and an actual tablet. Keep results from a physical device separate from these fixtures. A different result after changing the kernel, compositor or virtual GPU is useful evidence. Keep the revision, the test procedure and the original measurement together.
