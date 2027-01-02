# 从 UniXNU-XRING 可以验证到哪一步

**电脑上可以把小米公开的设备树交给原版 EFI 诊断程序，也能复现、修正两组接口编译错误。平板独立开机仍没有实测。** 本实验只用模拟器和 Mac 本地开发工具。从开机进入 Linux 的过程见[独立启动实验](../boot/)。

本次锁定 [UniXNU-XRING 172ccb2](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/README.md)。[上游设备记录](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/docs/devices.md)里还没有实体样机。项目采用[源码可见许可](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/LICENSE)。我们只发布自己的运行器和[汇总记录](observed.json)，没有打包上游代码、固件、SDK 或生成的 EFI 文件。

## 为什么看到 Q81A 也不能证明是真机

想象在同一台电脑上给诊断程序看三张设备说明书。它能认出其中一张的型号，但电脑里的处理器和外设一直没变。这个区别在串口日志里很容易被忽略。

1. 在 ARM64 Mac 上用 [Zig 0.14.1](https://ziglang.org/download/) 构建[原始入口](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/uefi/main.zig)，两个平台测试通过。无样本的程序 SHA-256 为 `990f644e7d9632e4a94c3fd2de2c257bf4eac5ae2aaa7211fdfa6b4aeae9e914`，与[上游发布的摘要](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/research/uefi.json)一致。
2. 从只读虚拟启动盘进入[我们写的测试程序](suite.zig)。它先调用原版探针，再把[由 MiCode 源码编译的三份设备树](../board/README.zh-CN.md)依次放入虚拟机内存，通过 [UEFI 配置表](https://uefi.org/specs/UEFI/2.11/04_EFI_System_Table.html)交给同一个探针。每次返回后，测试程序还原原表项，核对指针或表项缺失状态，释放测试页。最后再运行一次探针，检查初始结果与内存描述符数量是否恢复。
3. 另外调用三个按[上游回放方式](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/uefi/replay.zig)构建的程序，分别内嵌刚才的三份样本。每组共 8 次诊断，结束后必须看到 EDK II 启动菜单的记录。检查顺序、读取来源、板型、内存图及返回条件的逻辑见[串口核验代码](firmware.py)。

| QEMU virt 条件 | 原表和还原后的识别结果 | 虚拟显卡输出协议 GOP |
| --- | --- | --- |
| 开启 ACPI | 没有设备树表 | 无 |
| 开启 ACPI，添加虚拟显卡 | 没有设备树表 | 1280 × 800 |
| 关闭 ACPI | 其他板型 | 无 |
| 关闭 ACPI，添加虚拟显卡 | 其他板型 | 1280 × 800 |

四种环境里，配置表和内嵌两种路径都只认出 Q81A。Q18 手机和未合并板型的 O3 基底都返回其他板型。四次开机一共执行了 **32 次 EFI 诊断，完成 12 次配置表还原**。这里验证了三个不同问题。

- **读到了哪份说明书。** 即使日志同时出现 `source=firmware-table`、`board=Q81A`、`loaded_image_in_dt=ram`，也只说明程序从表中读到了匹配的数据，自己的加载范围落在样本声明的内存里。这个反例全程运行在 QEMU，未验证小米固件能提供该表，更没有测试 BL。
- **说明书是否完整。** 三段 RAM、中断控制器地址匹配，O1 参考入口碰到保留区，固定通信地址位于声明的 RAM 外，未读到初始内存盘。公开树数到 30 个固定区间，包含已禁用项，上游 OTA 样本数到 31 个。对照[两份树中的保留节点](../board/README.zh-CN.md#相同的内存总量仍可能有不同的保留区)，额外的固定区间是 `rsv_mem_xhgs` 的 64 KiB。另一个差异为已禁用的动态请求。这里没有把任一份静态树当作零售机器的可分配内存表。
- **输出从哪来。** GOP 只随虚拟显卡出现。探针仍报告虚拟机的 EL1、62.5 MHz 计时器。测试未驱动玄戒的屏幕、Mali GPU 或 UFS。固件关于随机源、变量服务、部分模块启动和缺少虚拟 TPM 的提示都保留在记录中。

[上游诊断说明](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/docs/uefi.md)区分了配置表与 UniXNU 早期传递启动参数的 HOB。本次没有提供 HOB，也没有进入操作系统。独立 Linux 的下一份有效证据仍应来自相同硬件和固件版本的启动环境、实际内存归属和可恢复的早期输出。

## 定位 3G 的两个编译阻断

[3G 原报告](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/3g/README.md)在 Linux 主机上生成了接口，两个语法检查都失败。我们从上游固定源码读取两段接口原文，只解析字符串，不执行上游 Python。实验用 Apple Clang 21.0.0、`bootstrap_cmds-138`、[Nyktis iig-port](https://github.com/Nyktis/iig-port/tree/ea6d147d668ca15d490da638012243fcd705f30d) 及同一份 [UniXNU 补丁](https://github.com/UniXNU/UniXNU/blob/bd69c18a676cbd106c6b0ec2ca0903cbbac884a1/scripts/linux/iig-port-darwin-target.patch)，目标为 `arm64-apple-macos13.0`。本次主机为 Apple 芯片 Mac，使用本机已安装的 macOS SDK 26.5 和 27.2。两组均检查实际链接产物中的 SDK 版本。原 WSL2 构建环境仍需独立验证。

| 输入 | 失败原因和最小改动 | 两套 SDK 上的结果 |
| --- | --- | --- |
| MIG 的 `Toy.defs` | 隔离默认包含路径后，找不到 `string.h`。提供 SDK 后，C 仍不认识 `word_t`。在 MIG 的整数类型声明加上 `ctype: int32_t`，让生成器输出标准 C 类型 | 客户端和服务端编译、链接，在同一应用内通过私有 Mach 端口交换两次消息。3408 + 2272 得到 5680，另一组按测试服务的定义拒绝越界结果 |
| IIG 的 `Math.iig` | 单独编译生成的实现缺少 `IORPCMessage`。只带系统头缺少 `Math`，只带生成头缺少 `OSMetaClass`。先包含 `DriverKit/OSObject.h`，再包含生成的 `Math.h` | 生成 ARM64 对象并链接动态库。符号表可见 `Sum_Invoke`，加载命令指向 DriverKit。没有加载该库、注册服务或运行驱动 |

[运行器](interfaces.py)没有补写系统声明。为在同一个进程运行客户端和服务端，编译服务端时单独更改同名函数的链接名，调用[本地测试实现](roundtrip.c)。两组实验只覆盖用户态生成接口，不能证明完整 Apple 目标 SDK、XRING 内核配置、平台驱动或 XNU 的链接可用。

## 如何读上游阶段

固定版本中有 63 个阶段目录。[索引](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/index.json)只列出 60 个，引用 60 个代码文件和 85 个不同的证据文件。[核验器](inputs.py)按目录检查 237 个代码、脚本和数据文件，另检查一份 EFI 记录。2M、2N、2O 虽有结果文件却没进入索引，3T、3Y、4A 还引用了 2O。这解释了为什么仅看索引会漏掉目标构建的关键信息。这里只核验已发布的材料，未逐个重跑 63 个阶段。

- [2M](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/2m/README.md)生成 BCM2837 通用配置文本。[2N](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/2n/README.md)核对了静态内存容量。[2O](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/2o/README.md)比较通用对象格式。三项都没有确定 O3 的实际运行配置。
- [2U](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/2u/README.md)验证编译器特性。[3J](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/3j/README.md)完成桩链接。[3O](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/3o/README.md)确认公开头文件集合仍有缺口。上面的本地接口结果补了一小段，无法从这些条件推导出可用内核。
- [4H](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/4h/README.md)仍将目标构建、链接、实机与系统交接列为未建立。[4L](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/stages/4l/README.md)处理单写者缓存标记写入失败，实验用的是模拟文件操作。

## 测到的时间花在哪里

同一台 Mac 用单核 TCG、虚拟 Cortex-A72、512 MiB 内存，串行运行四种环境各两轮。每个环境独立开机，8 个诊断在同次开机内完成。[EDK II 的菜单计时逻辑](https://github.com/tianocore/edk2/blob/edk2-stable202608/OvmfPkg/Library/QemuBootOrderLib/QemuBootOrderLib.c#L2373-L2417)允许无人操作的虚拟机直接进入测试。只对比 `-boot menu=on,splash-time=0` 和默认启动行为，未改变诊断内容、等待完成条件、CPU 模型或频率。

| 单次开机中位数，每列各 8 次 | 固件默认等待 | 无人值守 |
| --- | ---: | ---: |
| 启动进程到测试入口 | 5.375 s | 0.335 s |
| 启动进程到确认返回并退出模拟器 | 5.436 s | 0.400 s |
| 子进程 CPU 时间 | 0.506 s | 0.395 s |

16 次观测在对应条件下全部一致。主要节省了菜单等待，不能据此推断平板性能。计时不含编译，运行器即时输出每组耗时，机器和负载会影响结果，公开 JSON 仅比较稳定字段。

## 复现

在仓库根目录运行。第一组只需 Python 3.9 或更新版本，核对本地程序、输入版本与观测摘要，不启动模拟器。

```sh
python3 -B -m continuity.xring
python3 -B -m unittest discover -s tests -p test_xring.py
```

如已取得 [UniXNU-XRING 固定版本](https://github.com/Iristar16/UniXNU-XRING/tree/172ccb2909c1352cb81f8e34030038b12928eaea)，可单独运行 `python3 -B -m continuity.xring --audit 路径`。核验会检查实际目录和文件内容，不运行该项目的 Python 脚本。

要重新编译和运行，先准备[板级实验](../board/README.zh-CN.md#在电脑上复现)的 195 份 MiCode 输入及 Linux 压缩包，以及[基础启动实验](../uefi/README.zh-CN.md#复现)的 QEMU 11.2.0 和压缩 EDK II 固件。需要 Apple 芯片 Mac、已安装的开发工具、两版 macOS SDK、Apple Clang 21.0.0 和 libclang。启动器不下载 SDK 或更改开发工具配置。

以下可选步骤从公开源准备一个**新目录**。使用 [Zig 官方下载清单](https://ziglang.org/download/index.json)的归档摘要。LLVM 部分只取 [clang-c 头文件](https://github.com/llvm/llvm-project/tree/llvmorg-21.1.0/clang/include/clang-c)。如果已备好输入，可直接运行最后一组命令。

```sh
(
  set -eu
  mkdir -p .work
  mkdir .work/xring
  cd .work/xring
  repo=https://codeload.github.com/Iristar16/UniXNU-XRING
  curl -fLSs "$repo/tar.gz/172ccb2909c1352cb81f8e34030038b12928eaea" -o snapshot.tar.gz
  echo 'f3218b3078785f2e9d66684927affc7045f06c3a1889693fa2e5301a37f52aea  snapshot.tar.gz' | shasum -a 256 -c -
  mkdir xring
  tar -xf snapshot.tar.gz -C xring --strip-components 1
  curl -fLSs https://ziglang.org/download/0.14.1/zig-aarch64-macos-0.14.1.tar.xz -o zig.tar.xz
  echo '39f3dc5e79c22088ce878edc821dedb4ca5a1cd9f5ef915e9b3cc3053e8faefa  zig.tar.xz' | shasum -a 256 -c -
  tar -xf zig.tar.xz
  mkdir -p driverkit/clang-c
  cd driverkit
  raw=https://raw.githubusercontent.com
  curl -fLSs "$raw/Nyktis/iig-port/ea6d147d668ca15d490da638012243fcd705f30d/iig.cpp" -o iig.cpp
  patch_url="$raw/UniXNU/UniXNU/bd69c18a676cbd106c6b0ec2ca0903cbbac884a1/scripts/linux"
  curl -fLSs "$patch_url/iig-port-darwin-target.patch" -o iig-port-darwin-target.patch
  llvm="$raw/llvm/llvm-project/llvmorg-21.1.0/clang/include/clang-c"
  for name in BuildSystem CXDiagnostic CXErrorCode CXFile CXSourceLocation CXString ExternC Index Platform
  do
    curl -fLSs "$llvm/$name.h" -o "clang-c/$name.h"
  done
)
```

用板级实验生成三份未打包的 DTB，保留在 `.work/xring/dtbs`，供模拟器读取。只在实验目录中使用这些文件。它们不适合写入设备。

```sh
python3 -B -m continuity.board --run \
  --micode .work/board/micode --xring .work/xring/xring \
  --linux .work/kernel/linux-6.18.71.tar.xz --tools .work/tools/runtime \
  --save-dtbs .work/xring/dtbs
```

完整复跑时，`--inputs` 指定包含 `xring`、`dtbs`、`driverkit` 和 `zig-aarch64-macos-0.14.1` 的父目录。可用 `--qemu-root` 指向含 `bin` 和 `lib` 的目录，`--firmware` 指向压缩固件。Zig 主机测试显式使用本机 SDK 的系统根目录和 C 库，避免了默认链接时缺少系统符号的问题。

```sh
python3 -B -m continuity.xring --run --inputs .work/xring \
  --compare-menu --output .work/xring/check.json
python3 -B -m continuity.xring --verify .work/xring/check.json
cmp continuity/xring/observed.json .work/xring/check.json
```

可省略 `--compare-menu`，只运行四次无人值守启动。额外的菜单对照必须给出相同的观测数据。程序在临时目录构建，使用全新报告文件名，既不接入平板也不保存生成的镜像。Python 3.9.6 与 3.12.16 实跑的 JSON 逐字节一致。上游脚本、样本、工具链或固件更新后应重新核对差异。
