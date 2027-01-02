# 解锁之后，离独立启动还有多远？

**可以开始做移植。还没有可给小米平板 9 Pro Max 直接刷入的原生 macOS 镜像。** 这里的“独立”指开机进入目标系统，由它自己的内核管理硬件，不依赖已经启动的 Android。应用里的 ARM64 程序也可能直接在 CPU 上运行，单看流畅度分不出启动方式。

## 如果这台平板真的能解开启动锁

按 [Android 的设备状态定义](https://source.android.com/docs/security/features/verifiedboot/device-state)，解锁后可以尝试使用不由原厂签名的系统镜像。具体能启动哪些镜像、能否临时启动、哪些关键区域仍受保护，由设备实现决定。[关键区域](https://source.android.com/docs/core/architecture/bootloader/locking_unlocking)可以另设保护。启动锁与进入系统后的管理员权限是两件事。

| 用途 | 解锁能带来的便利 | 仍要补齐的条件 |
| --- | --- | --- |
| 在安卓中体验 iPadOS 或 macOS | [iDroid](https://github.com/tiann/iDroid/blob/e5342d980410c1d5d38ab020dce0621cac8c0031/README.md)本身无需解锁和 root | 真实的图形驱动、窗口、输入与应用兼容性。解锁不能证明 Apple 账户、商店下载或加密应用可用 |
| 保留 HyperOS，按需进入 Linux | [BoomJY](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock)提供锁定状态下的路线。若另有适配的启动镜像和可持续的管理权限，可能减少重启后重新准备环境的步骤 | 原方案仍要求临时 root。解锁本身不授予 root，不改变 GPU 驱动。还要验证画稿、休眠和返回安卓 |
| 开机直接进 Linux | 价值最大。在确认支持的前提下，可以试自己的内核和最小启动文件系统，逐步移植硬件支持 | 匹配机型的[启动镜像布局和厂商组件](https://source.android.com/docs/core/architecture/partitions/generic-boot)、设备树、存储、屏幕、触控、图形、电源与可靠的恢复途径 |
| [HXNU GSI](../eligibility.zh-CN.md) | 满足这份预发布的一个前提 | 仍需 DSU、内核和页大小等条件。它把 XNU 编译成[宿主 Linux 上的程序](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/doc/gsi/gsi.md)，并非裸机 macOS |
| 不经安卓直接启动 macOS | 使研究自有启动入口更有意义 | [UniXNU](https://unixnu.com/porting/)依赖可用的 UEFI、XNU 平台支持和设备驱动。其[主线图形路径](https://github.com/UniXNU/UniXNU/blob/871d478b4ea4d1e1475d879aec83e1349c0d0750/README.md)针对 Adreno。[其他 Mali 适配](https://github.com/Ken-u/MaliMetal/blob/ed4d549635fe993e3a24c85a63727399521c3ef6/README.md)可以参考，不能直接当作玄戒 O3 的驱动 |

截至 2027-01-02 核对的 [UniXNU-XRING 设备记录](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/docs/devices.md)写明尚无真机样本。[它的 UEFI 验证](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/docs/uefi.md)在 QEMU 已有固件中运行，Q81A 是回放输入。[设备树对照](https://github.com/Iristar16/UniXNU-XRING/tree/172ccb2909c1352cb81f8e34030038b12928eaea)还发现 O1 的参考引导地址和 O3 的保留内存冲突。这里没有使用 O1 或高通平板的镜像。

若要找人协助，先确认同一代号 `yingtian`、相同系统构建号、重启后是否仍未锁定、能否启动自制测试镜像以及失败后怎样回到原厂系统。临时 root 和开发者设置里的开关都不足以证明解锁。按[标准流程](https://source.android.com/docs/core/architecture/bootloader/locking_unlocking)预期数据会清空，先在另一台设备上验证作品能恢复。不要交出账号、验证码或私人画稿。依赖 [Play Integrity](https://developer.android.com/google/play/integrity/verdicts) 的应用可能改变可用功能。[小米海外 FAQ](https://www.mi.com/uk/support/faq/details/KA-07238/)所述 HyperOS 通道只面向中国大陆以外的设备，不能据此确认国行这台平板可以申请。

## 我们在 mini 上实际启动了什么

独立编写的[控制台程序](hello.c)只通过 [UEFI 系统表](https://uefi.org/sites/default/files/resources/UEFI_Spec_Final_2.11.pdf#page=174)输出几行文字，检查固件是否发布设备树或 ACPI 2.0 表。它不遍历硬件，不访问表的内容，不提供启动 Linux 或 macOS 的功能。另用相同的 Debian ARM64 内核和[最小用户程序](init)独立启动三次，检查第一个用户进程 PID 1 看到的硬件描述。

| QEMU 启动条件 | 启动内容 | 观察结果 |
| --- | --- | --- |
| EDK II，关闭 ACPI | 自写 EFI 应用 | 控制台可输出，看到设备树表 |
| EDK II，开启 ACPI | 同一个 EFI 应用 | 控制台可输出，看到 ACPI 2.0 表 |
| 不加载 EDK II | Linux 6.12.117 | PID 1，未见 EFI，设备树指向 QEMU virt |
| EDK II，关闭 ACPI | 同一个 Linux | PID 1，见到 EFI，设备树指向 QEMU virt |
| EDK II，开启 ACPI | 同一个 Linux | PID 1，见到 EFI 和 ACPI，未见设备树型号 |

[五次记录](observed.json)来自 [QEMU virt](https://www.qemu.org/docs/master/system/arm/virt.html)，它的设备树兼容字符串是 `linux,dummy-virt`。没有模拟小米启动锁、玄戒芯片或平板外设。控制台最后一行是在返回固件前打印，未验证返回后能继续加载其他程序。Linux 启动使用 QEMU 自己的内核入口，未启动桌面，三次均与安卓无关。

记录保留了固件随机源、变量服务、部分固件模块启动和缺少虚拟 TPM 的提示。两个使用设备树的 Linux 环境另有 PCI 地址范围提示。加入虚拟随机数设备后，Linux 不再报告缺少随机种子，不能据此断言所有固件功能正常。各组到达各自的检查点后由主机结束该次 QEMU 进程。

**下一项真机证据**是同一硬件和固件版本下有可靠恢复方式，再看能否运行无写入的最小程序、取得早期日志、重启回安卓。能输出文字之后才轮到独立内核、存储与驱动。对日常绘画优先的用户，在这些条件未确认前保留原厂系统。

## 复现

在仓库根目录可先离线核对。使用示例不会连接平板。

```sh
python3 -B -m continuity.uefi
python3 -B -m continuity --demo
python3 -B -m unittest discover -s tests -p test_uefi.py
```

重新实跑使用 Apple 芯片 Mac、[实验室的 QEMU 11.2.0 和内核输入](../../docs/vm.md)、[Android NDK r30](../panel/README.zh-CN.md)，以及 [QEMU 11.2.0 提供的 EDK II](https://github.com/qemu/qemu/blob/v11.2.0/pc-bios/edk2-aarch64-code.fd.bz2)。把压缩文件放到 `.work/uefi/edk2-aarch64-code.fd.bz2`。运行器核对输入摘要，只在临时目录构建程序和内存文件系统，禁用模拟器网络，不接磁盘，不调用 ADB 或 fastboot。除汇总 JSON 外不导出任何镜像。

```sh
python3 -B -m continuity.uefi --run --output .work/uefi-run.json
python3 -B -m continuity.uefi --verify .work/uefi-run.json
```

如已有缓存，使用 `--vm` 指向含 `Image` 和 `initramfs.gz` 的目录，`--qemu-root` 指向含 `bin` 和 `lib` 的 QEMU 安装根目录，`--ndk` 指向 NDK 根目录，`--firmware` 指向上面指定的压缩文件。所有生成结果都使用新文件名。
