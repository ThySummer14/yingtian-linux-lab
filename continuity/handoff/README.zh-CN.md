# 同一台虚拟机先检查两份平板设备树，再启动 Linux

**桥接成功。** 在一次 QEMU 开机里，[原版 UniXNU-XRING 探针](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/uefi/main.zig)先读原生树，依次从固件配置表读到 Q81A 官方 OTA 样本的 31 个固定保留区和 MiCode 样本的 30 个，再读回原生树。每次探针均明确返回 `handoff=disabled`。随后由[我们的桥接应用](bridge.zig)加载[同卷 EFI 应用](../boot/loader.c)，继续启动 4 KiB 页 Linux 6.18.71 到 PID 1 并关机。没有启动 XNU，没有接入平板，也没有让内核使用任何平板设备树。

## 检查了什么

QEMU 11.2.0 使用 TCG、Cortex-A72、768 MiB 内存、只读 FAT 虚拟盘、独立 EFI 变量快照和关闭网络的配置。每项重启一个新进程。[四项实跑记录](observed.json)均通过检查。

| 对照 | 观察 |
| --- | --- |
| direct | 直接从虚拟盘加载 EFI 应用和内核，作为 Linux 侧的设备树基准 |
| bridge | 探针依次识别其他板、Q81A 31、Q81A 30、其他板，UEFI 内存描述符数量依次为 61、62、62、61，随后进入 Linux |
| reject-copy | 只翻转私有备份末字节的一位，原始指针仍相同。启动前检查拒绝继续，未进入下一层 EFI 应用 |
| no-table | 改用 ACPI，固件没有原生 FDT，在读取平板样本之前终止 |

桥接应用检查原生根节点的型号和兼容标记，备份整份树。每次临时安装后先恢复原指针，逐字节核对，再释放样本页。下一层应用启动前再次核对。两级加载都检查父子关系和卷句柄。相关接口见 [UEFI 配置表](https://uefi.org/specs/UEFI/2.11/04_EFI_System_Table.html)和 [Boot Services](https://uefi.org/specs/UEFI/2.10/07_Services_Boot_Services.html)。

[最小 PID 1](init)检查 FDT 魔数、EFI 信息、只读启动盘、型号、兼容标记、GICv3 和内存节点。Linux 的 [EFI stub](https://docs.kernel.org/arch/arm/uefi.html)会写入 `/chosen`，因此在来宾里排除该节点，按路径排序后对其余 285 个导出属性逐项求 SHA-256，再对清单求 SHA-256。两次启动的结果一致。该比较覆盖 Linux 导出的属性，整份原生 FDT 的逐字节核对发生在启动 Linux 之前。固件仍报告随机源、模块启动和 TPM 相关提示，均列入记录。

## 复跑

在仓库根目录离线核对记录和测试，无需下载文件。

```sh
python3 -B -m continuity.handoff
python3 -B -m unittest discover -s tests -p test_handoff.py
```

实跑使用 Apple silicon Mac、Python 3.12、[探针输入目录](../xring/README.zh-CN.md)中的 Zig 0.14.1、固定版本的 `xring` 和 `dtbs/pad-merged.dtb`，以及独立启动实验的 QEMU、fdtoverlay、EDK II 固件、NDK r30、[4 KiB 内核](../stub/)和 BusyBox 归档。用下方变量指定这些本地目录。

```sh
python3 -B -m continuity.handoff --run --inputs "$XRING_INPUTS" \
  --chunks "$OTA_CHUNKS" --qemu-root "$QEMU_ROOT" --firmware "$UEFI_DIR" \
  --ndk "$NDK" --kernels "$KERNELS" --vm "$VM_DIR" --output .work/new-handoff.json
python3 -B -m continuity.handoff --verify .work/new-handoff.json
```

`--chunks` 使用[板级对照](../board/firmware.py)已核对的五份本地输入。也可显式改用 `--fetch` 读取固定范围。正式复跑全程使用本地输入。程序在私有临时目录重建样本，结束后移除临时虚拟盘、设备树、编译缓存与 EFI 文件。输出只含来源摘要和事件。未核验整份 OTA 的签名或真机固件行为。
