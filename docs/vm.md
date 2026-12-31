# Rebuild the ARM64 experiments

[Quick checks](../README.md#try-it-offline) · [Source notes](references.md) · [中文说明](../README.zh-CN.md)

The host runs Python and QEMU. Every guest starts with a fresh RAM-backed root, no network adapter, no host directory share and no physical input or storage device passed through. The guest has synthetic devices and private scratch files. All commands below run from the repository root as an ordinary user.

## Requirements

- Tested with ARM64 macOS, HVF, QEMU 11.2.0 and Python 3.9.6. The launcher can select KVM on an ARM64 Linux host with access to `/dev/kvm`. That host path has not been validated here. For x86 or Windows hosts, use [the offline checks](../README.md#try-it-offline) on Linux or macOS instead.
- Put `python3` (3.9+), `curl`, `bsdtar` and `qemu-system-aarch64` on `PATH`. No host Python packages are required. The VM has four vCPUs and 5,632 MiB of RAM. Allow roughly 12 GiB of free disk space for a fresh run and some headroom beyond the guest memory.
- The pinned downloads total about 1 GiB. Run one VM at a time. Leave `.work/` private and use a clean checkout. The launcher also recognizes an existing local QEMU runtime under `.work/tools/runtime/`. No emulator is bundled.
- Guest payloads in `vm/guest`, `firstboot`, `bridge`, `touch`, `kernel/*.sh`, `plugin` and `mobile` make temporary guest-only changes. Use the host launchers below. The boot path checks the lab command line and virtual disk serials.

## Run the core comparison

```sh
python3 vm/build.py --fetch --skip-plugin
python3 kernel/compile.py --fetch --no-vt
python3 kernel/compile.py --fetch
python3 vm/experiment.py core
```

The first command prepares a Debian bootstrap kernel and a minimal Arch Linux ARM root archive from [pinned inputs](../vm/inputs.lock.json). No Linux filesystem is extracted onto the host. The next two commands compile [Linux 6.18.71](../kernel/inputs.json) inside the bootstrap guest. Each build uses a newly created, zero-checked 5 GiB scratch disk. The target is the generic QEMU virt machine.

The final command runs ten separate guests. It prints a directory under `.work/results/run-…`. To recheck that specific folder, pass its printed path to `python3 verify.py`. For example, replace `RUN_DIRECTORY` in the following command.

```sh
python3 verify.py RUN_DIRECTORY
```

Individual comparisons can be repeated with `python3 vm/experiment.py firstboot`, `touch`, `live`, `bridge`, `isolated` or `session`. Each validates its own measurements. To regenerate one JSON file from its existing raw result, use `python3 vm/report.py RUN_DIRECTORY live`, substituting the desired comparison name. Use `python3 verify.py` without a path for the repository's saved set.

## What the core run checks

### 1. First boot

Both kernels enable `CONFIG_EXPERT` because Kconfig needs it to disable VT. [The report](../evidence/firstboot.json) lists differences between the generated configuration values in VT-on, VT-off order. The verifier rejects unrelated differences. Only the release suffix, terminal, console and dependent fonts should differ.

- The real systemd runs as PID 1. [The fixture](../firstboot/start.sh) copies the upstream owner unit's conditions and TTY settings. It redirects the marker paths, suppresses the splash pre-command, disables default dependencies and replaces owner creation with a marker. Controls model no pending work, pending work, and pending work blocked by a wipe marker.
- With VT disabled, the pending service fails with `208/STDIN` before the marker. With VT enabled it reaches the marker. Skipped units have different condition results.
- The real Omarchy generator writes two non-autologin configurations, one reset and one existing user. A greeter marker replaces the actual UI. The positive control deliberately holds the greeter until `timeout` returns 124. The negative control exits with 0 and logs a missing terminal without starting the marker. No authentication, passwords, autologin or full desktop login are tested.
- A small [libseat client](../firstboot/seat.c) tries the packaged seatd launch command with the Android VT override. The test calls the command itself and checks the socket. It never requests a device. The minimal root reports the service as disabled. In the simulated process with only video and render groups the connection fails. An extra seat group provides a positive control. This does not establish how the final image grants seat access.

### 2. Gesture service

[Three guests](../evidence/touch.json) use the same no-VT kernel, Hyprland, foot and software rendering. All start from the pinned Omarchy archive. One uses it unchanged. The second applies [the original diff](../third_party/omarchy/26041.patch). The third applies that diff followed by [the live refresh](../third_party/omarchy/26044.patch). Each patch is verified before boot and the affected files are hashed after application.

The board match is a fixture and service calls are recorded. Package installation, account and group operations, udev, evdev, uinput and Hyprland are real guest processes. The setup tests a deferred owner twice, then an existing owner. A separate account stays outside the touch group. The compositor runs with a test seatd session and the gesture helper launches directly. There is no full logind user session or Android service stack.

The substrate uses a synthetic panel and ten controls. Every probe tries read-only, write-only and read-write opens, then compares evdev discovery with the helper's actual tracker list. The normalized node arrays contain owner UID, group, octal mode, then udev classifications.

Each line in `actions` gives the step, active workspace and terminal workspace. A four-finger move changes `1 1` to `2 2`. A three-finger switch then produces `1 2`. Single and paired contacts leave both values unchanged. For both patched trees the upstream orientation function targets `Virtual-1` and a simulated state file replaces the sensor. Only these two trees run the 16-swipe rotation sweep.

### 3. Live setup without prior provisioning

[Two more guests](../evidence/live.json) test the gap that the preceding sequence hides. The owner already exists and the panel remains connected. There is no deferred hardware call before the measurement.

| Stage | What is observed |
| --- | --- |
| `before` | Unconfigured nodes and a control account |
| `registered` | The same devices immediately after one live hardware pass |
| `after-change` | A deliberate, separate change event on just the original panel |
| `hotplug` | New synthetic devices created after the first set is removed |

The probe compares a new process using the account's updated groups with a process using the previous supplementary groups. It does not perform a real logout. The manual event is sent **after** recording the difference. It is a positive control. A regular package update or a migration from a released image is outside this experiment.

### 4. Wayland presentation

An outer Hyprland gets the virtual seat. A client with no supplementary groups checks that direct panel and seat socket access are denied. [The test window](../bridge/window.c) submits a solid color through shared memory. [The guest harness](../bridge/bridge.py) samples an in-memory screenshot of the outer virtual output before, during and after display. It checks one through four simultaneous contacts without storing their coordinates.

The same test runs behind another Hyprland, once without extra groups and once with the render group. Each advertises a working Wayland connection but fails to present the color and reports buffer allocation errors. The client does not see a touch capability there. [This measured limitation](../evidence/bridge.json) is part of the expected comparison. A different result is worth investigating. Neither run uses Android's graphics stack.

### 5. Isolated reader

The [isolated experiment](isolated.md) uses the follow-up sources with a dedicated test identity for the raw reader. The session dispatcher has no direct panel access. The guest checks the four-code pipe, real workspace changes in every rotation and a final swipe after shutdown of the reader.

### 6. Lock and account handoff

The [session experiment](lifecycle.md) adds a controlled Wayland lock client, two successive desktop accounts and a guard for fingers held across reader startup. The guest uses its own Wayland scanner and compiler with the bundled [lock notification protocol](../third_party/hyprland-protocols/hyprland-lock-notify-v1.xml). It records 27 samples and seven independent channels. No host session or authentication service is involved.

## GPU and suspend suite

[Rebuild the graphics and sleep experiments](gpu-power.md#run-the-comparison) with the same bootstrap image, two additional no-VT kernels and nine [supplementary packages](../mobile/inputs.json). The host launcher is `mobile/trial.py`. This suite uses a separate results directory. The default run boots five guests and the optional window comparison adds two more.

## Optional Hyprgrass comparison

```sh
python3 vm/build.py --fetch --verify-only
python3 vm/experiment.py plugin
```

Run this after the kernel builds. It adds the [pinned sources and build tools](../plugin/inputs.json). The guest builds the unmodified sources of Hyprgrass and its wf-touch submodule with Meson. A build-local `glm.pc` describes the GLM headers and library provided by Arch's package.

**Known failure.** The plugin command returns nonzero after saving both measurements. We observed Hyprland exit status 139 on a normal exit request with the plugin loaded, including without the [four gesture bindings](../plugin/bind.lua). Both controls deny direct access to the panel for the session probe, and the evdev helper is absent. With bindings, all 16 swipe outcomes were correct. The crash's cause and relevance to hardware are unknown. A compositor plugin runs in the trusted compositor process. Its privileges differ from those of a separate helper.

`python3 vm/experiment.py all` runs the ten core guests followed by these two optional guests and propagates the shutdown failure. `verify.py` checks archived evidence and prints the failure explicitly. A zero exit from the verifier indicates consistent records. The plugin shutdown remains a separate failure.

## If a run stops

- Use `python3 vm/build.py --verify-only --skip-plugin` to check cached base inputs. With preloaded files you can omit `--fetch` from the build commands. Kernel source and its extra build packages are checked separately by `kernel/compile.py`.
- Arch ARM and Omarchy edge mirrors change over time. A missing file may need a trusted cache of the **same bytes**. A mismatched local file causes a stop. Do not change the pinned digest merely to make an error disappear. The hashes pin the inputs and cannot independently authenticate their origin.
- A full VM run retains serial logs, guest result archives and input manifests inside its unique result directory. Guest logs can contain transient runtime identifiers. Share only reviewed, normalized JSON. Keep the whole `.work/` directory out of Git.
- If you change kernel configuration or bootstrap sources, rebuild the affected images before retesting. Physical boot, licensing or distribution of firmware, OS updates and panel identification on a real tablet are outside this lab.
