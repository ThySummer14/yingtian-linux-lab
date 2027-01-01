# Yingtian deployment assistant

[中文使用说明](README.zh-CN.md) · [Reproduce the measurements](lab/README.md) · [Evidence](evidence/) · [Retail checklist](../docs/retail-runbook.md)

Yingtian helps prepare a Xiaomi Pad 9 Pro Max while keeping Android. It can assess a device, pin upstream releases, stage Linux files, back up exported work, and perform a **first installation of one selected Android app**. No retail tablet has been tested. This repository supplies no bootable tablet image, privileged installer, bootloader changes or Apple system files.

| Path | What the tool checks | Hardware work still needed |
| --- | --- | --- |
| HyperOS | Android services, available storage, display size, Wi-Fi switch, battery readings, and integrity of exported files | Open restored artwork in its app, check layers, stylus, keyboard and networking |
| Linux | BoomJY release layout, optional Arch Linux ARM cache, installed package names, rendering and sleep observations | Supported startup environment, full userspace deployment and return to Android on the vendor kernel |
| iPadOS / macOS | One shared iDroid APK, Vulkan capabilities, setup requirements and exported diagnostics | In-app setup, real windows, input and acceleration. macOS remains experimental |

Both 4 KiB and 16 KiB Android 37.2 guests reached the iDroid setup check. With host graphics at 8 GB the app reported it could draw. With SwiftShader it reported incomplete graphics support, and at 3 GB it reported low memory. All twelve trials stopped before firmware download. See the [release comparison](lab/README.md#release-comparison) before extrapolating to XRING devices.

## Try it offline

From a checkout of this repository on macOS or Linux, use Python 3.9 or newer. The tool and its Chinese guide use the standard library. You can use `python3 -m deploy` in the repository instead of the portable file for any of the commands.

```sh
python3 -m deploy make-kit --dest Yingtian-0.1.1
cd Yingtian-0.1.1
python3 yingtian.pyz check-kit .
python3 yingtian.pyz guide
```

Open `预览.html` for the self-contained example. On macOS, `启动.command` starts the terminal guide. Option 1 generates a new sample and option 2 performs a read-only scan. The menu puts new reports, exports and staging directories under `Yingtian/`. No device or network is needed for examples.

```sh
python3 yingtian.pyz doctor
python3 yingtian.pyz demo --output preview
python3 yingtian.pyz demo --case limited --output limited
python3 yingtian.pyz review preview/device.json --output replay
```

The cases are `reference`, `limited`, `update`, `wrong-device`, `return-failed` and `existing`. The HTML, `device.json` and `plan.json` are for inspection. No saved file authorizes an installation. Use fresh output directories. HTML actions display or copy commands and print a report.

## Prepare pinned releases

```sh
python3 yingtian.pyz prepare all --fetch
python3 yingtian.pyz stage-linux --dest Omarchy
python3 yingtian.pyz check-stage --dest Omarchy
```

`prepare` has `linux`, `idroid` and `all` targets. The [catalogue](catalog.json) pins the size and SHA-256 of [BoomJY v1.1.4](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/releases/tag/v1.1.4) and [iDroid v0.15.2](https://github.com/tiann/iDroid/releases/tag/v0.15.2). Only `--fetch` downloads missing files. You may supply the original files in `.work/deploy/cache/` or specify `--cache`. `--apksigner /path/to/apksigner` on `prepare` and `install` adds Android SDK signature and certificate verification. The tool refuses to overwrite mismatched files. The staging step extracts 177 files and adds the standalone switcher APK. Only three new host entry points get executable mode. Rechecking derives expected contents from the pinned inputs, independently of the staged manifest. No installation scripts are run.

### Optional Linux cache

```sh
python3 yingtian.pyz linux-cache --section base --fetch
python3 yingtian.pyz linux-cache --fetch
python3 yingtian.pyz linux-cache --json
python3 yingtian.pyz make-kit --contents full --dest Yingtian-full
python3 yingtian.pyz check-kit Yingtian-full
```

The complete cache is about **2.52 GB** under `.work/deploy/linux-cache/`. Select `--dest` for a different directory. Use repeated `--from-dir` arguments to reuse known-good inputs. Sections are `base`, `packages`, `metadata` and `all`. Rolling mirrors replace databases, packages and the archive named `latest`. Use an existing copy of the same bytes if a mirror has changed. The [locked transaction](linux.lock.json) is a snapshot. The signed base corresponds to the upstream builder's `--tarball` input. The upstream online installer does not automatically consume this offline package set and may still require a network connection.

The default `tool` kit includes the portable program, a preview, instructions and a macOS launcher. `apps` adds three pinned upstream files. `full` also copies the complete cache from the default directory or `--pool` and needs another 2.59 GB. Kit creation never downloads missing inputs. Check a kit using a separate trusted copy of the same tool version. Validation covers the original inventory, leaving user files alone. Keep all kits with third-party files and private backups out of public repositories.

## On a tablet

Install [Android SDK Platform-Tools](https://developer.android.com/tools/adb) and authorize the connection on Android. The tool uses the local ADB server on port 5037. Select a temporary `--transport ID` if multiple devices are visible. Reconnects invalidate an active target. Reports exclude serials, network names, raw logs and unrelated app names. Review device details before sharing.

```sh
python3 yingtian.pyz devices
python3 yingtian.pyz scan --output before
python3 yingtian.pyz backup --device Documents/Artwork --dest Yingtian/copy
python3 yingtian.pyz verify Yingtian/copy
python3 yingtian.pyz restore Yingtian/copy --dest Yingtian/test-open
python3 yingtian.pyz restore Yingtian/copy --to-device
```

Export work from your app first. The last command previews a restore. Adding `--apply` creates a fresh random directory under Android Documents and verifies the result by reading it back. For a desktop export use `backup --local ./Artwork --dest Yingtian/copy`. Backups are **plaintext** and only cover regular files and directories under the chosen export. Android sources must be subdirectories of `Documents`, `Pictures` or `Download`. The limit is 10,000 entries. Links, ambiguous names, most hidden files and common key files are rejected. Finder metadata and export-side `.nomedia` are ignored. Private app state, permissions and extended attributes are excluded. Keep your originals. Digests detect accidental changes and do not authenticate a backup to which someone else has write access.

```sh
python3 yingtian.pyz install idroid
python3 yingtian.pyz install switcher
```

These are previews. Adding `--apply` to exactly one command requests a first install of that APK for Android user 0. The tool rechecks the device, streams the exact verified bytes, requests no replacement and rechecks the installed version and APK digest. Existing copies are preserved. No apps are launched, removed or downgraded. Rescan if the outcome is uncertain.

For iDroid, start with automatic driver selection. Analyze an exported diagnostics ZIP with `python3 yingtian.pyz idroid-log idroid.zip`. Only allowlisted records are parsed, without extracting the archive. Keep the original ZIP private.

Inside a running Linux desktop, copy the portable file to a writable folder and use a regular account.

```sh
python3 yingtian.pyz linux-deps
python3 yingtian.pyz linux-libs
python3 yingtian.pyz linux-graphics
python3 yingtian.pyz linux-check --pair --save sleep.json
python3 yingtian.pyz linux-review sleep.json
```

`linux-deps` compares installed names and versions. With `--database` it reads an unpacked `var/lib/pacman` directory, including on macOS. `linux-libs` checks the display library needed by the Venus client against the library's internal name. Supply `--lib-dir` to inspect an unpacked `usr/lib` without loading code. The measured stable client needs .3 while the raw set supplies .4. The upstream compatibility link still has the .4 internal name. An alternate build needs .4 directly. See the [three controls](lab/README.md#graphics-and-sleep).

`linux-graphics` enumerates Vulkan adapters and independently draws three GLES frames. Offscreen accuracy does not establish desktop or game acceleration. Leave the terminal open for the paired check. Close and open the lid or play and exit a game, then press Enter. The review recomputes counter and power changes. A counter increase still requires checking live windows and input.

Back on the computer, use `python3 yingtian.pyz scan --before before/device.json --output after` on the same tablet. No persistent device ID is retained. Verify networking, artwork and input manually. Switch state alone cannot show connectivity.

Use `--json` on noninteractive commands. Exit 0 means the command completed, even if the report has blockers. Exit 2 indicates invalid input or operational failure, 3 indicates incomplete Linux cache, unresolved display library checks with `linux-libs` or unsuccessful GLES rendering and 130 indicates interruption.
