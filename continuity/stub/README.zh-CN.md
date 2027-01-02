# Linux 6.18.71 的 ARM64 EFI 启动入口

我们从[固定的上游源码](../../kernel/inputs.json)编出了两份可由 UEFI 识别的内核，目标是 **QEMU virt**。编译和静态检查在这一步结束。是否真正从固件进入 Linux、是否到达用户空间，要看启动实验。零售平板的固件、设备树和驱动都没有在这里运行。

## 解决了什么

之前的实验内核可以由 QEMU 直接加载。检查旧的 `virt.generated.config` 会看到 `CONFIG_EFI` 关闭。旧 `Image` 有 ARM64 标志，但其字节 60 至 63 给出的 PE 头偏移为零。把它改名为 `.efi` 也缺少固件要调用的入口。[此前的 UEFI 对照](../uefi/README.zh-CN.md)用的是 Debian 6.12.117，内核和初始内存盘由 QEMU 传入。

这次复用[基础配置](../../kernel/virt.config)与[原构建程序](../../kernel/compile.py)，只在临时目录中合入 [EFI 配置](efi.config)、页大小和版本后缀。arm64 的 `CONFIG_EFI` 会选中 `EFI_STUB` 和 `EFI_GENERIC_STUB`。固件可以从 PE 入口启动内核，启动参数和初始内存盘由外部提供。[Linux EFI stub 文档](https://docs.kernel.org/admin-guide/efi-stub.html)说明了文件路径和协议。

| 页大小 | 版本后缀 | 文件字节数 | 加载后映像字节数 | EFI 入口相对偏移 |
| --- | --- | ---: | ---: | ---: |
| 4 KiB | `-yingtian-lab-efi4k` | 8,540,672 | 8,912,896 | 6,807,812 |
| 16 KiB | `-yingtian-lab-efi16k` | 8,958,464 | 9,502,720 | 7,070,268 |

偏移相对于映像起点。它们没有给出玄戒 O3 的物理装载地址。16 KiB 版本还要求处理器支持对应的地址转换粒度。页大小不能仅凭机型或内存容量选定。

[核对程序](__main__.py)检查三组证据。

1. 对照[ARM64 启动规范](https://docs.kernel.org/arch/arm64/booting.html)，从 Linux 头读取字节序、页大小、有效映像大小与 PE 偏移。核实 PE32+ 架构为 AArch64，类型为 EFI 应用，入口落在有实际文件内容的可执行代码段。
2. 对照[实测摘要](observed.json)，从已知内核中解出 `IKCONFIG`，与随附的完整生成配置逐字节比较。核对设备树、PL011 串口、virtio 块设备和随机源、GPT、VFAT、ext4、tmpfs、外部 gzip 初始内存盘、栈保护和地址随机化。配置开启只能说明编入了相应能力。
3. 两种配置都关闭 ACPI，内置启动参数和内置初始内存盘来源为空。构建工具固定编译用户、主机、版本号与时间。每次都在独立虚拟磁盘中展开 Linux 源码。两种页大小各自从头重建后，内核与生成配置分别和首轮文件完全相同。

## 复现

在仓库根目录，可以不下载内核就核对记录和检查器。

```sh
python3 -B -m continuity.stub
python3 -B -m unittest discover -s tests -p test_stub.py
```

完整重建要使用支持 HVF 或 KVM 的 ARM64 主机。先按[虚拟机说明](../../docs/vm.md)准备依赖。新工作区可运行下面两条联网命令，已有固定输入时跳过。第二条会构建一份旧方案的基线内核。

```sh
python3 vm/build.py --fetch --skip-plugin
python3 kernel/compile.py --fetch
```

接下来依次在两台临时 Linux 虚拟机内编译。每次只启动一台，使用 4 个虚拟 CPU 和 5.5 GiB 内存，关闭虚拟网络。输出目录必须为新目录。

```sh
python3 -B -m continuity.stub --build --output .work/stub-kernels
python3 -B -m continuity.stub --check .work/stub-kernels
python3 -B -m continuity.stub --verify .work/stub-kernels/observed.json
```

`result/` 对应 4 KiB，`result16/` 对应 16 KiB。每个目录只保留 `Image` 与 `virt.generated.config`。`--check` 重新检查这些文件，`--verify` 只读记录。构建步骤不生成 Android 分区镜像，不连接设备。

## 性能测量

- 在同一台 Apple 芯片 Mac 上固定 4 个虚拟 CPU 和 4 个编译任务。旧脚本每 8 秒轮询一次。在 4 KiB 实验中，来宾 Bash 分别在 `make` 返回和脚本继续执行时读取 `EPOCHREALTIME`。旧脚本多等了 1.844 秒，[同步等待](../../kernel/make.sh)只多等约 23 微秒。两次虚拟机总用时分别为 79.7 秒和 77.1 秒，编译本身也有波动。这是一次配对测量，不能把全部差值都归因于等待方式。
- 在同一台 Mac 上用 Python 3.12 交替检查同一份本地文件各 40 次。把查找内置配置的两次 `bytes.find` 改为一次有首尾标记的匹配后，完整检查的中位用时从 4.16 降到 3.30 毫秒（4 KiB），从 4.32 降到 3.45 毫秒（16 KiB）。相同数据在内存中单独计算 SHA-256 就需要 2.32 和 2.43 毫秒。每次检查仍重读文件并核对完整摘要。这组数据反映主机检查开销，不能据此推算平板性能。
