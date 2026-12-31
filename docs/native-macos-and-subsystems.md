# Native (Non-VM) macOS Host Interface, Linux 6.18 Audit, and Unified `virglrenderer`

[中文说明](native-macos-and-subsystems.zh-CN.md) · [Follow-up fixes](followup.md) · [Evidence](../evidence/) · [References](references.md)

This report tracks two parallel tracks for Xiaomi Pad 9 Pro Max (`yingtian` / XRING O3):
1. Remaining Linux kernel subsystem audits against `MiCode/Xiaomi_Kernel_OpenSource` (`b0fd01e5735d`).
2. **Non-VM native macOS** research centered on [`AFK-surf/xnulinux`](https://github.com/AFK-surf/xnulinux) (`e1aacf6ce301`), where `xnu.ko` and `fki.ko` run directly at EL1 inside Linux without a hypervisor.

**Scope and limits:** All builds and runtime runs execute in disposable ARM64 QEMU 11.2.0 HVF guests (`Linux 6.18.71`, CPU `llvmpipe`). **No Apple proprietary binaries, kernelcaches or IPSWs enter the lab.** **Retail `yingtian` hardware remains untested.**

---

## 1. Linux 6.18 Subsystem & EL1 `nvhe` Audit (`MiCode` `b0fd01e5735d`)

| Subsystem / File | Source Observation | Impact on Linux & `xnulinux` (`nvhe`) |
| --- | --- | --- |
| `xring_smmu_o3` (`xring_smmuv3.c`, `xring_io_pgtable.c`) | 26 `#if IS_ENABLED(CONFIG_XRING_PKVM_SMMU)` guards cover **every** `smmu_el2_mod_call()` and `pkvm_smmu_s2_map_pages()` site (**0 unguarded** in either file). `xring_smmu_tcu_ctrl_power` (`L4625`) and `xring_smmu_tbu_ctrl_power` (`L4693`) use direct EL1 MMIO Q-channel handshakes; `ias = min_t(..., ias, VA_BITS)` (`L2662/2669/2675`) adapts dynamically to 48-bit VA. | Must rebuild `xring_smmu.ko` with `CONFIG_XRING_PKVM_SMMU=n` for EL1 `nvhe`; stock `=y` binaries call EL2 unconditionally. Hardware EL1 write access on retail silicon remains unverified. |
| `xring_pkvm_smmu` (`pvsmmu/xring-smmu-v3-kvm-pv.c:1021`) | Returns `0` immediately when `!is_protected_kvm_enabled()`. `Kconfig` defaults to `n`. | Graceful no-op under `kvm-arm.mode=nvhe`. |
| `dpu_smmu` (`display/dpu/dpu_smmu.c`, `BUILD.ddk:201`) | `BUILD.ddk:201` hardcodes `-DCONFIG_DPU_VEU_SMMU_ENABLE`, calling `display_el2_mod_call()` at `dpu_smmu.c:132`. A non-SMMU `#else` fallback already exists at `L216-234`. | Remove `-DCONFIG_DPU_VEU_SMMU_ENABLE` when targeting `nvhe`. |
| Mali GPU (`avalon_r56p0-15bet0`) & `mitee` | `mali_kbase_xr_pm.c:65-129` calls only `xring_smmu_tcu_ctrl` / `tbu_ctrl`. No direct EL2 HVCs or 39-bit VA hardcoding were found in `mali_kbase_xr_hw_access.c` or `mitee/dynamic_mem.c`. | Note for bare-metal `UniXNU`: `xring_o3_gpu.dtsi` maps `0xD2000000` size `0x580000` (`> 0x480000`), forcing `am_standalone = true` with single `IRQAW` SPI `0xB6` (`GPU_ID_PRODUCT_IMAX`). |
| MT6653 BT (`pre_cal_mode=2`) | Unlike XRING O1 (`MT6639`), `btmtk_char_dev.c:558` and `btmtk_proj_sp.c:551` already include `connv3_get_pre_cal_mode() == 2`. Only `btmtk_pwr_on_uds_work` (`btmtk_proj_sp.c:2042`) omits it. | Main `bt_open` path is already patched in O3 source. |
| Dual `ktz8866b`, 8× `sia9197`, `nanosic,803` | Dual `ktz8866b-1/-2@11` share `ktz8866b_dev_list`; 8× `sia9197` PAs require Omarchy's raw ALSA ioctl `0xc4c85513` and `disable-mmap`; `nanosic,803@4c` quirks suppress `MT_TOOL_PALM`. | Active Focus Pen pressure/side-buttons remain dependent on encrypted BLE / proprietary `libthp` on Linux (per O1 precedent). |

---

## 2. `xnulinux` Host Modules on ARM64 Linux `6.18.71`

Evidence: [xnulinux-618.json](../evidence/xnulinux-618.json) (`python3 verify.py --followup`).

| Experiment | Kernel / Flags | Verified Result |
| --- | --- | --- |
| `fki.ko` build + userspace tests (`VA_BITS_48`) | `6.18.71-yingtian-lab-fki` (`4K`, `VA_BITS_48`, `ZONE_DEVICE=y`, `gcc 16.1.1`) | Zero-patch, zero-warning `fki.ko` (`rc=0`); `ifacetest.ko`, `hctest.ko` and 6 helpers `rc=0`; `chan` and `window` pass under `asan+ubsan`. |
| `fki.ko` runtime (`VA_BITS_48`) | `nokaslr mem=4096M cma=64M`, `carve_base=0x140000000` (`256 MiB`) | `fki_version()=6`, `fki_caps()=0xc`, **`iface` `20/20`** (incl. `undef_ok=true`, `carve_overlap_refused=-16`), **`hostcall` `9/9`**. |
| **`VA_BITS_39` negative control** | `6.18.71-yingtian-lab-fki-va39` (`PGTABLE_LEVELS=3`, matching stock `MiCode` `gki_defconfig`) | `fki.ko` compiles (`rc=0`), loads silently (`insmod rc=0`), and passes `mem`/`enter`/`fault` because `fki_arch_init()` does **not** check `TCR_T1SZ(48)`. Calling exported `fki_window_l1()` via `winprobe.ko` logs `unsupported TTBR1 page-table format (need 4K pages, 4-level 48-bit VA, no LPA2)` and returns **`-95` (`-EOPNOTSUPP`)**. |
| `xnu.ko` (APSL-2.0) build, `kotest`, and probe | `6.18.71-yingtian-lab-fki` (`VA_BITS_48`) | Zero-patch build (`rc=0`, `105,048` B, 1 GCC 16 warning at `xnu_main.c:446`); `xnu-ko/test/run.sh` (`kotest`) passes **`85/85`** under `asan+ubsan`; `insmod xnu.ko` without `image=` runs `xnu_init()` (`FKI caps 0xc`), exits cleanly with `-ENOENT` (`-2`), **0 Oops/BUG/panic**, and `rmmod fki` returns `0`. |

**Takeaway:** A stock HyperOS GKI 6.18 kernel cannot host `xnulinux` directly due to `CONFIG_ARM64_VA_BITS_39=y`, module signing, and pKVM-protected DPU/SMMU modules. `insmod fki.ko` succeeding is **not** proof of `VA_BITS_48` compatibility.

---

## 3. Unified `virglrenderer` Dual-Stack Verification

Evidence: [unified-virgl.json](../evidence/unified-virgl.json) and rebased patch [virglrenderer-7b0f9d6a-linux-opcode39.patch](../third_party/virglrenderer/virglrenderer-7b0f9d6a-linux-opcode39.patch).

Previously, `xnulinux`'s `0002-vkr-shm-resource-by-host-pointer.patch` failed 3/3 hunks against `omarchy-pkgs`'s `virglrenderer` `07a5bc398d`. Pinning `xnulinux`'s upstream base (`virglrenderer` `7b0f9d6ad3a8` + `venus-protocol` `v1.1.3` from `virgl/venus-protocol`) unifies both stacks cleanly:

- **Patch matrix (`--fuzz=0`)**:
  - `0001-vkr-tombstone-failed-pipelines.patch`: `rc=0`.
  - `0002-vkr-shm-resource-by-host-pointer.patch`: `rc=0`.
  - Rebased `virglrenderer-7b0f9d6a-linux-opcode39.patch` (`4,307` B, 4 `vtest/*` files; drops the obsolete `meson.build` hunk since `7b0f9d6ad3a8` `L508` already enables `subdir('vtest')` when `!with_host_windows`): `rc=0`.
- **Reproducible artifacts (`-Drender-server-worker=process`, `default_with_vrend`)**:
  Two independent VM builds produced identical SHA-256 digests for `libvirglrenderer.so.1.11.0` (`2,415,912` B, `11ae306b...`), `virgl_render_server` (`1,822,768` B, `8c4d79a8...`), and `virgl_test_server` (`216,576` B, `8b222483...`).
- **Dual-stack tests on the exact same binaries**:
  - `xnudrmd` (`VIRGL=1`): links `/usr/local/lib/libvirglrenderer.so.1`; `make VIRGL=1 test-virgl` **`rc=0`** (`Vulkan 1.4.370`, `6000` rounds flat FDs, `255` clients / `256` renderer processes).
  - Omarchy Hyprland `0.57.2` + Aquamarine `0.16.0-2.4` over `virgl_test_server --venus --no-virgl --no-fork --multi-clients`: **exact parity** with the earlier `07a5bc398d-opcode39` (`thread`) baseline — `vtest_command_id_error: false` everywhere, both `LIBGL_ALWAYS_SOFTWARE=1` attempts boot `wayland-1`, `omarchy_zink_sw_control` exits `0`, `server_alive_end=true`, `signals=[]`.

CPU-proxy limitations (`drmPrimeFDToHandle` / `create_blob` under `llvmpipe`, no real `grim` frame over Venus) remain unchanged from [venus-repro.json](../evidence/venus-repro.json).

---

## 4. Open Items

- Retail `yingtian` test of a custom `CONFIG_ARM64_VA_BITS_48=y`, `CONFIG_ZONE_DEVICE=y`, `CONFIG_XRING_PKVM_SMMU=n`, non-`CONFIG_DPU_VEU_SMMU_ENABLE` Linux 6.18+ kernel (`kvm-arm.mode=nvhe`).
- Verify whether XRING O3 ATF/TZ permits EL1 direct SMMUv3 MMIO writes when `CONFIG_XRING_PKVM_SMMU=n`.
- Full XNU kernel collection boot (intentionally out of scope here; requires user-supplied OS assets).
- Bare-metal `UniXNU` remains far higher effort than `xnulinux` because it must reimplement O3 UEFI, DPU, UFS, Mali v15 AM/AW0 (`IRQAW` `0xB6`), and Darwin `arm64e` PanVK v15.

---

## 5. Open-Source PureDarwin `kc-free.bin` EL1 Boot, `CONFIG_ARM64_PAN` A/B & SMP (`cpus=2`)

Evidence: [puredarwin-el1.json](../evidence/puredarwin-el1.json) (using only `AFK-surf/xnulinux` release `v2026.12.8` `apple-kc-kit.tar.gz`, SHA-256 `e83df801...cc1c`, `kc-free.bin` `74,399,744` B, **zero Apple proprietary binaries**).

| Case | Kernel Config | Verified Outcome |
| --- | --- | --- |
| `va48_no_pan_control` (`cpus=1`) | `6.18.71-yingtian-lab-fki` (`# CONFIG_ARM64_PAN is not set`) | Boots `Darwin Kernel Version 25.5.0`, `corecrypto` (Mbed TLS), `PureDarwin AMFI`, `XnuDrm`, `XnuShm`, `nfs`, `XnuChan`, `XnuEthernet`, `XnuCPU` to `Waiting on IOMedia Apple_HFS`, then panics at `2.32s` (`switches=116`): `context switch with PAN disabled @pcb.c:533` (`0` Linux Oops, clean `rmmod`). |
| **`va48_with_pan_smp` (`cpus=1`)** | `6.18.71-yingtian-lab-fki-pan` (`CONFIG_ARM64_PAN=y`) | Sustains **`5.52s`** past `Waiting on` (`switches=1008`), **`0` XNU panic**, `echo 1 > stop_run` acked (`rc=0`), clean `rmmod xnu` + `rmmod fki`. |
| **`va48_with_pan_smp` (`cpus=2` SMP)** | `6.18.71-yingtian-lab-fki-pan` (`CONFIG_ARM64_PAN=y`) | Brings **`cpu 1 online`** (`XnuCPU: CPU 0` + `CPU 1`), sustains **`5.72s`** past `Waiting on` (`switches=1086`), **`0` XNU panic**, **both CPUs** ack `stop_run=1`, clean `rmmod xnu` + `rmmod fki`. |
| `va39_real_xnu_negative` (`cpus=1`) | `6.18.71-yingtian-lab-fki-va39` (`PGTABLE_LEVELS=3`) | Real `xnu.ko` + `kc-free.bin` rejected at `fki_window_l1()` (`-95` `-EOPNOTSUPP`, `darwin_banner_seen: false`, `0` Linux Oops). |

Additional findings captured in [puredarwin-el1.json](../evidence/puredarwin-el1.json):
- **Live `test-virgl` `15/15` with `lavapipe`**: Arch `vulkan-swrast` installs `/usr/share/vulkan/icd.d/lvp_icd.json` (not `lvp_icd.aarch64.json`). With `rlim_max=4096`, `more blobs than 1024 descriptors` hits `dma_buf_size -1` at allocation `1362` (`1362 × 3 = 4086` FDs); raising `RLIMIT_NOFILE` hard limit to `16384` passes **`15/15` (`rc=0`)**, including live `/dmabuf:` `device memory`. Deploy `xnudrmd` with `LimitNOFILE=16384` or higher.
- **Hosted Linux tools**: `xnu-vt` (`80,168` B), `xnu-sound-play` (`71,280` B) and `xnu-usb` (`72,992` B) all build cleanly (`rc=0`).
- **Complete 4-module `MiCode` pKVM audit**: `pkvm_console`, `pkvm_lib`, and `xring_pkvm_display` lack `is_protected_kvm_enabled()` guards; `dpu/BUILD.ddk:201,230` hardcodes `-DCONFIG_DPU_VEU_SMMU_ENABLE` and hard-depends on `xring_pkvm_display`, while `dpu_sec_drm.c` and `dpu_tui.c` contain `0` EL2/HVC calls.
- **Remaining limits**: no HFS+ root disk (`pd.img`) was attached (stops at `Waiting on IOMedia Apple_HFS`), and retail `yingtian` hardware remains untested.
