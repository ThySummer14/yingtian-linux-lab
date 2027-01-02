# 小米平板 9 Pro Max 多系统交接清单

更新于 2027-01-02。目标设备为 `yingtian / Q81A`。**下一项先补齐同版驱动依赖，再让平板能输出第一条 Linux 启动日志。当前没有可刷包。** 所有开机观测均来自 Mac mini 上的 ARM64 虚拟机。没有平板样机，没有解锁或写入任何设备。

## 最终要交付什么

保留 HyperOS、画笔和作品。用户能主动选择进入独立 Linux，在本机写代码、打开画稿、用键鼠工作，休眠后继续，最后可靠返回安卓。部署助手能先检查机型和版本，再检查备份与恢复条件，清楚提示哪些功能实测可用。长期探索 macOS 与 iPadOS，分别记录安卓内的 iDroid 体验与独立 XNU 启动。用户已有 Mac，购机可以等到实际能力明确后再决定。

第一阶段的成功标志是平板**不先启动安卓**，从可恢复入口运行到 Linux 的第一个用户程序 PID 1，能看到版本和真实设备树，随后正常重启回原厂系统。可以先用小米同版通用内核 GKI，后续再替换为自编内核。解锁状态、启动入口、内核适配、可日用桌面各自需要证据。

## 已完成

- [x] [自编 Linux](../continuity/boot/README.zh-CN.md) 经固件自行找盘启动，11 组中有 3 组预期拒绝。4 KiB 与 16 KiB 两种页大小都能进 Arch、Sway 和终端。5 次桌面、10 个整帧均核对通过。
- [x] [原厂内核](../continuity/stock/README.zh-CN.md) 取自 `OS4.0.100.3.XBMCNXM`，未改内核。先做 4 组内存启动，再做 [5 组磁盘实验](../continuity/ufs/README.zh-CN.md)。正常组经虚拟 PCI UFS 进入只读 Arch，用 USB 键鼠打开双层画稿、隐藏彩环，软件合成画面逐像素一致。缺配置、错误总线、交换盘位、缺画稿盘时均停止。没有验证真机 UFS 或显示。
- [x] [板级对照](../continuity/board/README.zh-CN.md) 发现 MiCode 和同版 OTA 分别有 30 与 31 个固定保留区。不能把静态设备树当作运行时内存地图。[编译实验](../continuity/bringup/README.zh-CN.md) 把 9/11 个可编译对象提高到 11/11，6 个模块可单独链接。整组仍缺下列 9 个符号。
- [x] [UniXNU-XRING](../continuity/xring/README.zh-CN.md) 原版 EFI 诊断探针完成 32 次对照。另做[同一次开机交接](../continuity/handoff/README.zh-CN.md)，恢复 QEMU 设备树后进入 Linux。排除 `/chosen` 后 285 项属性与直启一致。两个错误对照均在进入内核前停下。MIG、IIG 的最小接口验证完成，尚未启动 XNU、macOS 或 iPadOS。
- [x] [性能对照](../continuity/boot/performance.zh-CN.md) 测了 72 次冷启动和 588 次整帧核对。自编 Linux 在 Mini 上从启动 QEMU 到核对首帧的中位数为 511 毫秒，主要省去固件和串口等待。该数据不预测平板开机或游戏表现。

![自编 16 KiB Linux 虚拟机实际画面，等待虚拟键盘输入](boot-16k.png)

## 下次先在 Mini 完成

| 顺序 | 具体行动 | 完成标准 |
| --- | --- | --- |
| 1 | 续读同一 OTA 的默认 4 KiB `vendor_boot`，核对驱动名称、硬依赖、软依赖、加载顺序、版本与内核导出 | 建立可复现的只读索引。分清原厂是否打包、源码是否能编、运行时是否可加载 |
| 2 | 核完 `system_dlkm`、`vendor_dlkm`、`odm_dlkm`。先核对每个片段及整分区摘要，再在隔离环境只读检查 EROFS。对照串口、存储、显示与 GPU 依赖 | 所有缺项有来源或标为未知。只读取元数据，不加载厂商模块 |
| 3 | 按下表寻找实际符号提供者，核对 MiCode 的产品选择、导出和条件编译，重新构建并运行 MODPOST | 10 处缺失引用逐项归零或明确外部依赖。保留未修改源码的对照，不填空实现 |
| 4 | 对照同版设备树和模块顺序，整理早期控制台、时钟、复位、供电与 UFS 启动条件 | 明确首个能观测的输出、所需依赖、内存保留区及停止条件。再核实实机入口 |
| 5 | 把独立启动证据页接入部署助手，复用 `python3 -B -m continuity`。检查桌面和窄屏 | 页面区分虚拟机、静态检查、实机三类证据。现有 v0.2.0 助手未包含此页 |
| 6 | 后续再查 Hyprland 退出 139、默认 Venus 软件代理首帧失败、触笔和休眠。Apple 路线独立追踪 | 保留原失败案例。Linux 能稳定启动并返回安卓后再考虑日用桌面和 XNU 平台移植 |

| 引用方 | 当前找不到的符号 |
| --- | --- |
| `media-dvfs` | `ddr_vote_dev_request`、`xctrl_ddr_sync` |
| `xr-clk` | `dmd_client_record`、`dmd_register_client`、`dmd_unregister_client`、`xr_pmic_reg_read`、`xr_pmic_reg_write`、`xrsp_ffa_direct_message` |
| `xr_ip_reset` | `xrsp_ffa_direct_message`，与上一行重复一次 |
| `xr_pm_comm` | `set_sr_keypoint` |

以上来自[此次链接检查](../continuity/bringup/observed.json)。`xr_uart` 的软依赖写成 `xring_hwspinlock`，实际模块名为 `xr_hwspinlock`。私有样本中硬件锁排第 32，串口排第 34，不能据此认定出厂系统会失败。

## 从断点继续

在实验仓库根目录执行下列命令可以离线核对公开成果，无需设备、固件或登录账号。

```sh
python3 -B -m continuity
python3 -B -m continuity.ufs
python3 -B -m continuity.bringup
python3 -B -m continuity.handoff
python3 -B -m unittest discover -s tests
```

以下路径仅对应此次 Mini 工作区，均相对于仓库根目录。`.work` 不在 Git 中。原始输入、二进制和日志留在私有工作区。下载和虚拟机已停止。

- `.work/boot-0102/vendor/` 保留第 0–3、32 块等已核验片段。先读 `CHECKPOINT.zh-CN.md`，在该目录运行 `sh resume.sh offline`。索引当前有 332 个模块、89 项加载顺序。下次继续时用 `sh resume.sh fetch` 补第 4–9 块，仍需逐个核对模块。
- `.work/boot-0102/own/dlkm/` 保留原型和 8 个已核验操作。`odm_dlkm` 已完整读取，`system_dlkm` 收到 0–3，`vendor_dlkm` 收到 0–2。总计 8/34。前两份未完成的分区仍须补齐。下次在仓库根目录设 `export b="$PWD/.work/boot-0102" PYTHONPATH="$PWD"`，进入 `"$b/own/dlkm"` 后运行 `"$HOME/.local/bin/python3.12" -B more.py`。先核查缺块与错误记录，原型不会自动得出兼容性结论。
- `.work/boot-0102/stock/` 保存已核验的内核输入，`board-fw/`、`board/micode/`、`board/final312/`、`bringup/clone/`、`replay/sources-pack/` 位于同一层级，分别对应 OTA 设备树片段、公开源码、编译树、驱动输入和探针工具。自编内核在 `.work/stub-kernels/`。

## 到手后分阶段验收

1. [只读检查](retail-runbook.zh-CN.md)机型、版本、内存页、实际启动状态。先备份导出作品，试恢复到新目录并用原应用打开。确认同版本官方恢复材料、可恢复入口和失败后的返回方法。
2. 有可靠恢复路径且设备明确支持时，优先验证非持久的最小内存启动、早期日志和重启回安卓。无法确认入口或恢复条件时停在只读检查。不要把本仓库的 QEMU 产物写入平板。
3. 依次检查内存与中断、只读存储、USB 键鼠、显示、触控、网络、音频、GPU、电源和休眠。首次桌面必须能保存并重开测试文件，再返回安卓复查画笔和文件。
4. 独立路线受阻时，保留 HyperOS，另行验证借用 Android 内核的 Omarchy 或米粒方案。独立 macOS 还需要适用的固件交接、XNU 平台支持和外设驱动，不能仅凭 BL 解锁或 EFI 识别板型推断成功。
