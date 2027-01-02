# 用 yingtian 公开更新包里的 Linux 内核启动虚拟机

**这里用的是小米平板 9 Pro Max 更新包里的 Linux 内核，运行它的硬件是 QEMU virt。** 没有接入平板。虚拟机不运行安卓系统或小米引导程序，未加载外部厂商模块。实验不判断真机启动锁、分区恢复、图形加速或待机能力。

后续的[只读 UFS 实验](../ufs/README.zh-CN.md)用同一个内核进入 Arch 图形会话。下文的四次对照专门检查内存启动。

## 我们独立核对了什么

[UniXNU-XRING 的 OTA 记录](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/research/ota.json)提供了版本、位置和交叉核对用的摘要。我们重新读取小米 `bn.d.miui.com` 上的 `OS4.0.100.3.XBMCNXM` 更新包，依照 [AOSP 更新清单](https://android.googlesource.com/platform/system/update_engine/+/refs/heads/main/update_metadata.proto)和 [Android 启动头](https://source.android.com/docs/core/architecture/bootloader/boot-image-header)解析。完整的来源路径在 [ota.py](ota.py)。

| 数据 | ZIP 起点（字节） | 读取字节数 |
| --- | ---: | ---: |
| ZIP 头与 payload 元数据 | 0 | 379,394 |
| payload 属性 | 10,839,974,977 | 157 |
| boot 的压缩操作 | 17,071,182 | 12,816,428 |

单次实验读取 13,195,979 字节，占整个 10,839,978,592 字节包的约 0.122%。下载器要求 HTTPS 206、准确的范围和长度。服务器忽略 Range 时直接停止。对照属性中的元数据摘要后，逐一验证 48 个操作的输入摘要、位置和输出长度。按清单顺序计算完整 96 MiB boot 分区的 SHA-256。核对的是上述片段与 boot 内容，未完成整份 OTA 的签名或全包核验。

- boot v4 中有一份 43,006,464 字节的未压缩 ARM64 Linux `Image`。boot 头部的命令行为空，ramdisk 和签名长度字段均为零。这里的签名长度不能说明整包签名状态。
- Linux 版本为 `6.18.21-android17-5-gc3cd730ba182-abogki587179908-4k`。PE32+ 入口位于可执行代码段，入口相对偏移 35,880,276 字节，映像占用 43,712,512 字节。不能据此指定真机装载地址。
- 从内核解出的构建配置有 230,607 字节。内存页为 4 KiB，虚拟地址宽度为 39 位，物理地址宽度为 48 位。配置启用 EFI stub、设备树、PL011 串口、ext4、VFAT、F2FS 和 UFS 通用框架。UFS 的板级控制器、时钟和供电还需要单独的硬件证据。
- [Android 通用内核架构](https://source.android.com/docs/core/architecture/kernel/generic-kernel-image)允许把相当一部分支持放在外部模块里。这份内核把 `VIRTIO_BLK` 与 `VIRTIO_PCI` 编译为模块，关闭 `HW_RANDOM_VIRTIO`、`VIRTIO_MMIO`、`DEVTMPFS` 和 ACPI。没有检查这些模块是否随平板出厂。关闭主线 Panfrost 与 Panthor 也不能说明安卓中的 Mali 加速状态。

## 真正跑到了哪里

把核对过的原始 `Image` 与[实验室自编的 4 KiB 内核](../stub/README.zh-CN.md)分别放进 QEMU 11.2.0 的 ARM64 virt 虚拟机。每台使用 Cortex-A72、TCG、768 MiB 内存和虚拟设备树，没有磁盘或网卡。两条路径均由 QEMU 提供 `-kernel` 和 `-initrd`。第二条额外装入 EDK II 固件，不需要也没有使用小米固件。这个对照没有检验固件自己查找磁盘内核的能力。

| 内核 | 直接加载 | 经 EDK II | 来宾注册 virtio 块设备驱动 | 来宾注册 virtio 随机源驱动 |
| --- | --- | --- | --- | --- |
| 更新包 Linux 6.18.21 | 到达新根目录并关机 | 到达新根目录并关机 | 未见 | 未见 |
| 实验室 Linux 6.18.71 | 到达新根目录并关机 | 到达新根目录并关机 | 已见 | 已见 |

四次都使用同一份 BusyBox 和[自写的第一个用户进程](init)。它读取运行中内核的 `/proc/config.gz`，逐一匹配从二进制中提取的配置摘要，在 `/proc/filesystems` 确认 ext4、VFAT 和 tmpfs 已注册。然后在内存中建立独立的 tmpfs 根目录，执行 `switch_root`。切换后再次检查 PID 1 和根目录类型，确认旧标记消失，由新子进程写入文件，父进程读回内容，最后由来宾发出关机请求。结果还要求 QEMU 成功退出，单独看到串口文字不算通过。

**对部署的影响**在于初始用户空间可以不依赖安卓框架。两种内核都能跑同一段 Linux 程序。若想改为磁盘根目录，更新包内核还需要与其匹配的存储驱动。这里的虚拟块设备驱动和真机 UFS 控制器是不同问题。实验没有挂载 UFS、验证触屏或进入图形桌面，重启后 RAM 中的文件也不会保留。

更新包内核的内置启动参数含 `console=ttynull`。实际命令行保留了后来传入的 `console=ttyAMA0`，PL011 上正常收到了用户进程消息。没有修改内核、加载外部模块或替换驱动。两次运行都报告 KVM 与 HYP 不可用。四次都有 PCI 地址范围提示。使用 EDK II 时还保留了固件随机源、部分模块、变量服务与 TPM 的提示。实验只认上述明确完成的检查点。

## 解压与核对耗时

在 12 个逻辑核的同一台 Mac 上，用 Python 3.12 交替测试三种实现，各十次。计时从已读入内存的压缩片段开始，覆盖 48 个操作的输入摘要、解压、完整分区摘要与内核摘要，结果均相同。串行中位数 471.09 毫秒，按核数并行解压后 83.01 毫秒，待内核字节收齐就同时核对内核与分区剩余部分后为 **69.63 毫秒**。这段代码的处理速度约为原来的 6.8 倍。没有把网络传输和启动时间混入结果。

另做了 20 次分项测量。核对并解压第一块的中位数为 20.08 毫秒。完整 96 MiB 分区的顺序摘要为 27.34 毫秒，约 3.68 GB/s。当前算法要先取得第一个完整块才能启动分区摘要，这两步合计约 47.42 毫秒，给出了本机这条处理路径的粗略下界。它不能用来推算玄戒 O3 的速度。

## 复现

仓库只保存[观测摘要](observed.json)。默认操作不联网。

```sh
python3 -B -m continuity.stock
python3 -B -m unittest discover -s tests -p test_stock.py
```

需要重新核对小米公开来源时，第一条命令只做静态检查。第二条另需按[虚拟机准备说明](../../docs/vm.md)和[自编内核说明](../stub/README.zh-CN.md)准备环境，并放好[固定的 EDK II](../uefi/README.zh-CN.md)。两条命令都会从头读取三段数据，可以直接选第二条完成两项工作。输出文件使用新文件名。

```sh
python3 -B -m continuity.stock --inspect --fetch
python3 -B -m continuity.stock --run --fetch --output .work/stock-run.json
python3 -B -m continuity.stock --verify .work/stock-run.json
```

若已有合法取得的三份私有片段，可把 `--fetch` 换为 `--parts 目录`。按表格顺序命名为 `header.src`、`properties.src` 和 `boot.src`。片段只在本机保存，勿加入仓库。运行器使用空白临时目录，结束后不导出任何内核或分区文件。
