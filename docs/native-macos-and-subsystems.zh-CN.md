# 原生（免虚拟机）macOS 宿主接口、Linux 6.18 审计与统一 `virglrenderer`

[English](native-macos-and-subsystems.md) · [后续补丁对照](followup.zh-CN.md) · [实验数据](../evidence/) · [开源参考](references.md)

本页汇总针对小米平板 9 Pro Max（`yingtian` / 玄戒 O3）的两条并行研究线：
1. `MiCode/Xiaomi_Kernel_OpenSource`（`b0fd01e5735d`）剩余 Linux 子系统与 EL1 `nvhe` 兼容性审计。
2. **不开虚拟机**的原生 macOS 路线，聚焦 [`AFK-surf/xnulinux`](https://github.com/AFK-surf/xnulinux)（`e1aacf6ce301`，`fki.ko` + `xnu.ko` 直接在 Linux EL1 同核同 MMU 运行）。

**实验边界**：全部编译与运行均在 ARM64 QEMU 11.2.0 HVF 虚拟机（`Linux 6.18.71`、CPU `llvmpipe`）完成，**不含**任何 Apple 闭源镜像/IPSW，**未在零售 `yingtian` 平板验证**。

---

## 1. `MiCode` 6.18 子系统与 EL1 `nvhe` 审计

| 子系统 / 文件 | 一手源码事实 | 对 Linux / `xnulinux`（`nvhe`）的影响 |
| --- | --- | --- |
| `xring_smmu_o3`（`xring_smmuv3.c`、`xring_io_pgtable.c`） | 26 处 `#if IS_ENABLED(CONFIG_XRING_PKVM_SMMU)` 严密覆盖**全部** `smmu_el2_mod_call()` 与 `pkvm_smmu_s2_map_pages()`（未保护调用计数均为 **`0`**）；TCU/TBU Q-channel 握手（`L4625/4693`）为纯 EL1 MMIO；`ias = min_t(..., ias, VA_BITS)` 动态兼容 48 位 VA。 | `nvhe` 下须以 `CONFIG_XRING_PKVM_SMMU=n` 重编 `xring_smmu.ko`（不可直接复用原厂 `=y` 模块）；真机 EL1 写权限仍待实测。 |
| `xring_pkvm_smmu`（`pvsmmu/xring-smmu-v3-kvm-pv.c:1021`） | `!is_protected_kvm_enabled()` 时直接返回 `0`；`Kconfig` 默认 `n`。 | `kvm-arm.mode=nvhe` 下自动 no-op。 |
| `dpu_smmu`（`display/dpu/dpu_smmu.c`、`BUILD.ddk:201`） | `BUILD.ddk:201` 硬编码 `-DCONFIG_DPU_VEU_SMMU_ENABLE`，触发 `dpu_smmu.c:132` 的 `display_el2_mod_call()`；`L216-234` 已有 `#else` 纯 `dpu_hw_mmu_top_init()` 回退。 | 切 `nvhe` 时需移除 `-DCONFIG_DPU_VEU_SMMU_ENABLE`。 |
| Mali GPU（`avalon_r56p0-15bet0`）与 `mitee` | `mali_kbase_xr_pm.c:65-129` 仅调用 `xring_smmu_tcu_ctrl` / `tbu_ctrl`；未在 `mali_kbase_xr_hw_access.c` 或 `mitee/dynamic_mem.c` 发现直接 EL2 HVC 或 39 位 VA 硬编码。 | 对裸机 `UniXNU`：`xring_o3_gpu.dtsi` 映射 `0xD2000000` 大小 `0x580000`（`> 0x480000`），运行时强制 `am_standalone = true` 与单路 `IRQAW` SPI `0xB6`（`GPU_ID_PRODUCT_IMAX`）。 |
| MT6653 蓝牙（`pre_cal_mode=2`） | 不同于 O1（`MT6639`），`btmtk_char_dev.c:558` 与 `btmtk_proj_sp.c:551` 已包含 `connv3_get_pre_cal_mode() == 2`；仅 `btmtk_pwr_on_uds_work`（`L2042`）未加。 | O3 主路径 `bt_open` 已内置修复。 |
| 双 `ktz8866b`、8× `sia9197`、`nanosic,803` | 两颗 `ktz8866b` 共用 `ktz8866b_dev_list`；8 路 `sia9197` 需保留 Omarchy 的 raw ALSA ioctl `0xc4c85513` 与 `disable-mmap`；`nanosic,803@4c` quirks 屏蔽 `MT_TOOL_PALM`。 | 参照 O1 经验，主动笔压感/侧键仍依赖加密 BLE 与闭源 `libthp`。 |

---

## 2. `xnulinux` 宿主内核模块在 Linux `6.18.71` 的实测

数据凭证：[xnulinux-618.json](../evidence/xnulinux-618.json)（运行 `python3 verify.py --followup` 离线核验）。

| 实验 | 内核配置 | 已核实结果 |
| --- | --- | --- |
| `fki.ko` 编译与用户态测试（`VA_BITS_48`） | `6.18.71-yingtian-lab-fki`（`4K`、`VA_BITS_48`、`ZONE_DEVICE=y`、`gcc 16.1.1`） | `fki.ko` 零补丁零告警编译通过（`rc=0`）；`ifacetest.ko`、`hctest.ko` 与 6 个辅助程序 `rc=0`；`chan`/`window` 通过 `asan+ubsan`。 |
| `fki.ko` 运行时（`VA_BITS_48`） | `nokaslr mem=4096M cma=64M`、`carve_base=0x140000000`（`256 MiB`） | `fki_version()=6`、`fki_caps()=0xc`；**`iface` `20/20`**（含 `undef_ok=true`、`carve_overlap_refused=-16`）；**`hostcall` `9/9`**。 |
| **`VA_BITS_39` 负对照** | `6.18.71-yingtian-lab-fki-va39`（`PGTABLE_LEVELS=3`，对齐原厂 `MiCode` `gki_defconfig`） | `fki.ko` 编译 `rc=0`、静默加载 `insmod rc=0` 且 `mem`/`enter`/`fault` 全过（因 `fki_arch_init()` **不检查 `TCR_T1SZ(48)`**）。经 `winprobe.ko` 实调 `fki_window_l1()` 后打印 `unsupported TTBR1 page-table format (need 4K pages, 4-level 48-bit VA, no LPA2)` 并返回 **`-95` (`-EOPNOTSUPP`)**。 |
| `xnu.ko`（APSL-2.0）编译、`kotest` 与联调 | `6.18.71-yingtian-lab-fki`（`VA_BITS_48`） | 零补丁 `rc=0`（`105,048` B，仅 `xnu_main.c:446` 1 条无害告警）；`kotest` 以 `asan+ubsan` 通过 **`85/85`**；无 `image=` `insmod xnu.ko` 执行到 `FKI caps 0xc` 后以 `-ENOENT`（`-2`）安全退出，**`0` Oops/BUG/panic**，`rmmod fki` 返回 `0`。 |

**关键结论**：原厂 HyperOS GKI 6.18 不能直接承载 `xnulinux`（受阻于 `VA_BITS_39`、模块签名与 pKVM DPU/SMMU）；且**不能**以 `insmod fki.ko` 成功判断内核满足 `VA_BITS_48` 要求。

---

## 3. 统一版 `virglrenderer` 双栈闭环验证

数据凭证：[unified-virgl.json](../evidence/unified-virgl.json) 与 rebase 补丁 [virglrenderer-7b0f9d6a-linux-opcode39.patch](../third_party/virglrenderer/virglrenderer-7b0f9d6a-linux-opcode39.patch)。

此前 `xnulinux` 的 `0002-vkr-shm-resource-by-host-pointer.patch` 在 `omarchy-pkgs` 的 `07a5bc398d` 上 3/3 hunk 失败。改用 `xnulinux` 锁定的 `virglrenderer` `7b0f9d6ad3a8` + `venus-protocol` `v1.1.3`（源：`virgl/venus-protocol`）后，两套补丁可共存于同一二进制：

- **补丁矩阵（`--fuzz=0`）**：`0001` `rc=0`、`0002` `rc=0`、rebase 版 opcode-`39`（`4,307` B，剔除 `7b0f9d6ad3a8` `L508` 已放开的 `meson.build` hunk，保留 4 个 `vtest/*` 文件）`rc=0`。
- **可复现产物（`render-server-worker=process`，`default_with_vrend`）**：两次独立 VM 构建产出 SHA-256 完全一致的三件套：`libvirglrenderer.so.1.11.0`（`11ae306b...`）、`virgl_render_server`（`8c4d79a8...`）、`virgl_test_server`（`8b222483...`）。
- **双栈联调**：
  - `xnudrmd` 链接 `/usr/local/lib/libvirglrenderer.so.1`，`make VIRGL=1 test-virgl` **`rc=0`**（`Vulkan 1.4.370`、`6000` 轮稳定、`255` 客户端 / `256` 渲染进程）。
  - Omarchy Hyprland `0.57.2` + Aquamarine `0.16.0-2.4` 下与此前 `07a5bc398d-opcode39`（`thread`）**行为完全一致**：全部 `vtest_command_id_error: false`、两种 `LIBGL_ALWAYS_SOFTWARE=1` 启动 `wayland-1`、`omarchy_zink_sw_control` 返回 `0`、`server_alive_end=true`、`signals=[]`。

CPU `llvmpipe` 代理下既有的 `drmPrimeFDToHandle` / `create_blob` 限制与 [venus-repro.json](../evidence/venus-repro.json) 一致。

---

## 4. 待真机确认与后续项

- 自编 `CONFIG_ARM64_VA_BITS_48=y`、`CONFIG_ZONE_DEVICE=y`、`CONFIG_XRING_PKVM_SMMU=n`、移除 `-DCONFIG_DPU_VEU_SMMU_ENABLE` 的 `yingtian` Linux 6.18+ 内核（`kvm-arm.mode=nvhe`）实机验证。
- 核实玄戒 O3 ATF/TZ 在 `CONFIG_XRING_PKVM_SMMU=n` 下是否允许 EL1 直接读写 SMMUv3 寄存器。
- 完整 XNU 内核集合启动不在本仓库范围内（需用户自备合法系统镜像）。
- 裸机 `UniXNU` 需重写 O3 UEFI、DPU、UFS、Mali v15 AM/AW0（`IRQAW` `0xB6`）与 Darwin `arm64e` PanVK v15，工程投入显著高于 `xnulinux`。

---

## 5. 纯开源 PureDarwin `kc-free.bin` EL1 原生启动、`CONFIG_ARM64_PAN` A/B 与双核 SMP

数据凭证：[puredarwin-el1.json](../evidence/puredarwin-el1.json)（仅使用 `AFK-surf/xnulinux` `v2026.12.8` `apple-kc-kit.tar.gz`，SHA-256 `e83df801...cc1c`，`kc-free.bin` `74,399,744` B，**零 Apple 专有文件**）。

| 对照用例 | 内核配置 | 实测结果 |
| --- | --- | --- |
| `va48_no_pan_control`（`cpus=1`） | `6.18.71-yingtian-lab-fki`（`# CONFIG_ARM64_PAN is not set`） | 启动 `Darwin Kernel Version 25.5.0`、`corecrypto`、`PureDarwin AMFI`、`XnuDrm`/`Shm`/`Chan`/`Ethernet`/`CPU` 至 `Waiting on IOMedia Apple_HFS`，`2.32s`（`switches=116`）触发 `pcb.c:533`（`0` Linux Oops，正常卸载）。 |
| **`va48_with_pan_smp`（`cpus=1`）** | `6.18.71-yingtian-lab-fki-pan`（`CONFIG_ARM64_PAN=y`） | 在 `Waiting on` 后持续存活 **`5.52s`**（`switches=1008`），**`0` `XNU panic`**，`stop_run=1` 优雅停机，`rmmod xnu`/`fki` 均 `rc=0`。 |
| **`va48_with_pan_smp`（`cpus=2` SMP）** | `6.18.71-yingtian-lab-fki-pan`（`CONFIG_ARM64_PAN=y`） | **`cpu 1 online`**（`XnuCPU` CPU 0 + CPU 1），持续存活 **`5.72s`**（`switches=1086`），**`0` `XNU panic`**，**双核均响应 `stop_run=1`**，`rmmod xnu`/`fki` 均 `rc=0`。 |
| `va39_real_xnu_negative`（`cpus=1`） | `6.18.71-yingtian-lab-fki-va39`（`PGTABLE_LEVELS=3`） | 真实 `xnu.ko` + `kc-free.bin` 在 `fki_window_l1()` 精确返回 `-95`（`-EOPNOTSUPP`），`darwin_banner_seen=false`，`0` Linux Oops。 |

同批补充核验结果：
- **`test-virgl` 真实 `lavapipe` `15/15` 全绿**：Arch `vulkan-swrast` ICD 文件名为 `/usr/share/vulkan/icd.d/lvp_icd.json`；默认 `rlim_max=4096` 时 `more blobs` 在第 `1362` 次分配触顶 `dma_buf_size -1`（`1362 × 3 = 4086` FDs），提至 `16384` 后 **`15/15` `rc=0`**（建议 `xnudrmd` 单元设 `LimitNOFILE=16384`）。
- **宿主工具**：`xnu-vt`（`80,168` B）、`xnu-sound-play`（`71,280` B）、`xnu-usb`（`72,992` B）全部 `rc=0`。
- **完整 4 模块 pKVM 审计**：`pkvm_console`、`pkvm_lib` 与 `xring_pkvm_display` 均无 `is_protected_kvm_enabled()` 保护；`dpu/BUILD.ddk:201,230` 硬编码 `-DCONFIG_DPU_VEU_SMMU_ENABLE` 并硬依赖 `xring_pkvm_display`，`dpu_sec_drm.c` / `dpu_tui.c` 为 `0` EL2/HVC 调用。
- **边界**：尚未在零售 `yingtian` 真机验证。

---

## 6. PureDarwin `v2026.12.1` ARM64 用户态 EL1 启动与 `CONFIG_PREEMPT` A/B

数据凭证：[puredarwin-userland.json](../evidence/puredarwin-userland.json)（仅使用纯开源 `PureDarwin/PureDarwin` `v2026.12.1` 镜像与 `kc-free.bin`，**零 Apple 专有文件**）。

| 阶段 | 内核 / 环境 | 实测结果 |
| --- | --- | --- |
| `pd_image_build` | 免 `sudo` `hdiutil` + `tar -xzpf` + `/sbin/fsck` + HFS+ Catalog B-tree 属主回填 | `512 MiB` HFS+ `pd.img`（`2af42f1d...c290`、`ROOT_UUID=FB4D9D1C-FE27-4A03-BEC7-7E94A2E15F50`）；修补 `9,056` 条叶记录（`6` 项覆盖）；`disableJournal`、`fsck_hfs -fn` 与 `diskutil verifyVolume` 均 `rc=0`；`-owners on -readonly` 下核心路径均为 `uid=0, gid=0`。`libicucore.A.dylib` 原已签名，其余 3 个 ICU dylib（`libicudata/i18n/icuuc.76.1.dylib`）未签名，ad-hoc 重签后通过 `codesign -v`。 |
| **`preempt_none_negative_control`** | `6.18.71-yingtian-lab-fki-pan`（`CONFIG_PREEMPT_NONE=y`） | `fki_enter()` 的 `preempt_disable()` 退化为空操作、`faulthandler_disabled()` 恒为 `false`。引导核 CPU 0（`xnu_init()`，`current->mm != NULL`）在 `fault.c:620` 误入 `die_kernel_fault()`（`ESR=0x000000009600004f`），绕过 `__do_kernel_fault` kprobe 导致 `insmod` 带着关闭的中断被终止（`el0exc=93,069`）。 |
| **`preempt_kernel_build`** | `6.18.71-yingtian-lab-fki-preempt`（`CONFIG_PREEMPT=y`、`CONFIG_PREEMPT_COUNT=y`、`ARM64_PAN=y`、`VA_BITS_48=y`） | 零补丁编译 `fki.ko`（`91,216` B）与 `xnu.ko`（`105,064` B）均 `rc=0`（`89.1s`）。 |
| **`puredarwin_single_user_shell`** | `cpus=2`、`-s` | 进入 EL0 `zsh`，回显 `PD_MARKER_START`、`Darwin 25.5.0 ... arm64`、`hw.ncpu: 2`、`hw.memsize: 612368384`、`kern.ostype: Darwin`、`kern.osrelease: 25.5.0`、`uid=0(root) gid=0(wheel)`、`lo0`、`ls /`、`PD_MARKER_END`、`PD_RW_OK`；`halt` 干净卸载停机（`natural_exit=true`、`stop_sent=false`、`insmod_rc=0`、`0` Oops、`0` panic、`rmmod xnu`/`fki` `0`）。 |
| **`puredarwin_multi_user_probe`** | `cpus=2`、多用户 `launchd[1]` | 完整跑通 `launchd[1]` → `launchctl[2]` → `mount[3]` → `getty`（`Darwin/arm64 (localhost) (console)`）→ `uname -a`、`id`（含 `admin`）、`PD_MULTI_END` → `halt` 依次停止 7 个守护进程。**`0` Oops**、**`0` panic**、`natural_exit=true`、`insmod_rc=0`、`rmmod xnu`/`fki` `0`（写入 `50` 个 `4K` 块）。 |

已知边界：
- 单用户 `/sbin/fsck` 因 `df /` 返回 `root_device` 而打印 `No such file or directory`，但 `PD_RW_OK` 读写成功且单用户/多用户分别改动 `27` / `50` 个 `4K` 块。
- 多用户第 1 行（`echo PD_MULTI_START`）被 `getty` 登录提示吞掉（`marker_start_out=false`、`marker_end_out=true`）。
- 上游 `PureDarwin v2026.12.1` 未包含 `AFK-surf/PureDarwin` `b3b4b2812f` 的 `posix_spawnattr_init` 清零修复；长期运行仍建议包含该补丁。
- 零售 `yingtian` 真机尚未测试（后续真机 6.18+ 内核清单须补入 `CONFIG_PREEMPT=y` / `CONFIG_PREEMPT_COUNT=y`）。
