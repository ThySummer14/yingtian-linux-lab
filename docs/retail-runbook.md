# Retail `yingtian` test runbook

[中文说明](retail-runbook.zh-CN.md) · [Follow-up fixes](followup.md) · [Touch-only session check](session.md)

Use [scripts/yingtian-collect-summary.sh](../scripts/yingtian-collect-summary.sh) to capture compact, redacted snapshots on a retail Xiaomi Pad 9 Pro Max (`yingtian`) running Linux. The script performs zero sysfs writes, reads no credentials and redacts IPv4/IPv6 addresses, MACs, UUIDs and serials.

**For BoomJY, start with the [read-only observations](../comparison/README.md#observing-a-tablet).** The service checks and DPMS commands below assume an upstream-style systemd session. The container blanks the backlight. Skip the forced DPMS step in that environment. Absence of a systemd unit alone says little about GPU acceleration there.

## Before you start

Record (without serial numbers, accounts, IPs or full raw logs): HyperOS build version, Omarchy commit (e.g. `854aa42` or with the [three follow-up patches](../third_party/omarchy/README.md#proposed-follow-up-patches)), boot path (unlocked native vs locked-BL container) and whether the fixes are applied. Keep a continuously running hardware-accelerated window ready that logs application-level `DOWN`/`UP` touch events.

## Phase 0 — Baseline identity and renderer

```sh
./scripts/yingtian-collect-summary.sh --phase baseline > baseline.json
```

Confirm `platform.dt_compatible` / `platform.mali_gpuinfo` identify `yingtian` / `Mali-G2-Ultra-NX`, `vulkan.deviceName` and `opengl["OpenGL renderer string"]` are **not** `llvmpipe`, `venus_socket.is_socket` is `true`, and `loa-venus.service` is `active`.

## Phase 1 — Single DPMS `Off -> On` backlight check

Run over SSH so a blank panel does not trap the session:

```sh
hyprctl dispatch 'hl.dsp.dpms({ action = "off" })'
sleep 2
cat /sys/class/drm/card0-DSI-1/dpms
hyprctl dispatch 'hl.dsp.dpms({ action = "on" })'
sleep 1
./scripts/yingtian-collect-summary.sh --phase post > dpms-check.json
```

Confirm visually whether the backlight lights up. If it stays dark, test a `±1` brightness write nudge first, then `bl_power` `4 -> 0` plus brightness, recording which step actually restores visible light.

## Phase 2 — Three consecutive `s2idle` cycles

Test two lid-close cycles (`SW_LID`) and one power-button cycle:

1. Show distinct state A in the persistent GPU window.
2. Run `./scripts/yingtian-collect-summary.sh --phase pre > cycle1-pre.json`.
3. Suspend and wait at least 15 seconds, then wake.
4. Without restarting the app or Vulkan connection, verify the backlight is visibly on, the **same window** updates to distinct state B, and the **first** finger tap produces both `DOWN` and `UP` in the app.
5. Run `./scripts/yingtian-collect-summary.sh --phase post > cycle1-post.json`.

## Phase 3 — Standby drain and external display (`DP-out`)

- **Unplugged standby**: Run `--phase pre`, leave the lid closed unplugged with fixed radio settings for at least 1 hour, wake and run `--phase post` to compute `%/h` or `mW`.
- **External display**: Connect a USB-C/DP dock and run `./scripts/yingtian-collect-summary.sh --phase dp > dp-out.json` to capture `DP-*` status, modes and docked lid-close behavior (`HandleLidSwitchDocked=ignore`).

## Pass criteria

| Item | Pass | Fail |
| --- | --- | --- |
| Hardware GPU | `Mali-G2-Ultra-NX` and non-`llvmpipe` GL renderer | CPU fallback or no output |
| Real `s2idle` | `suspend_stats.success` `+1`, `fail` `+0`, valid `pm_wakeup_irq` | Counter unchanged or `-EBUSY`/`-EAGAIN` |
| Backlight recovery | Visibly lit and `dpms == "On"` after every wake | Lit framebuffer on dark panel or `dpms` stuck `Off` |
| Persistent window | State A -> B without restarting window or `loa-venus` | Freeze, blank/black frame, client crash or `NRestarts` bump |
| First app tap | First tap emits full `DOWN` + `UP` | Missed tap or requires restarting `loa-thp` |

## Redaction checklist

- Share only summary JSONs and observed outcomes; never upload full `journalctl`/`dmesg`, personal screenshots or videos.
- Confirm zero serial numbers, usernames, SSIDs/MACs, IPs or keys appear in output.

## ARM64 VM smoke-test receipt

The collector and `loa-venus.service` gate were smoke-tested inside the ARM64 CPU-`llvmpipe` VM (`3.9s`, archive `20,480` bytes, SHA-256 `f86557b5b1534001a7b94d38ec0b0e30fa4b2f4888498c8dd00b0edb5f63e868`). Full normalized fields are checked in [sleep-ab.json](../evidence/sleep-ab.json) (`phases.verify_kit`). This smoke test validates the script and unit ordering only, not retail `yingtian` hardware.
