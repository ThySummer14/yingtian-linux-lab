# 玄戒 O3 上的 Linux 能认出哪些硬件？

**先验证早期输出，保留内存启动的 Linux。暂时不要让通用内核接管平板里的存储。** 玄戒 O3 的存储和 GPU 都要通过 SMMU 把外设使用的内存地址映射到系统内存。小米和通用 Linux 用相同的名字标识这颗控制器，却对每个设备要提供几个参数有不同要求。这里实跑了两份驱动里的检查函数，找到了一个可以复现的差异。没有连接平板。

[实验记录](observed.json) · [编译过程](build.py) · [设备树核对](tree.py) · [驱动核对](drivers.py) · [上一个模拟启动实验](../uefi/README.zh-CN.md)

## 同一个名字，驱动接受的参数不同

[小米的 O3 设备树](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-dts/xring_o3/soc/xring_o3_smmu.dtsi#L10-L29)给 **8 个** `arm,smmu-v3` 节点各写了 `#iommu-cells = <3>`。我们编译了 Q81A 的设备树，逐条解析 `iommus` 引用和提供者。UFS、USB 的 DWC3 子节点、GPU、显示控制器都引用了其中的节点。

把两份驱动各自的 `arm_smmu_device_dt_probe` 和 `arm_smmu_of_xlate` 原函数提取到临时目录，分别在 Mac 上用 Clang 编译。[小型测试程序](probe.c)模拟读属性、记录传给下一层的参数个数，把无关的驱动选项、日志和一致性查询替换为空操作或固定值。每个用例都提供属性，第二个函数只在第一个函数通过后运行。下表的参数个数不包含设备树引用本身。

| 对照输入 | [Linux 6.18.71 驱动](https://github.com/gregkh/linux/blob/v6.18.71/drivers/iommu/arm/arm-smmu-v3/arm-smmu-v3.c#L4743-L4763) | [MiCode 的 O3 驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/xr_mem/smmu_o3/xring_smmuv3.c#L4422-L4446) |
| --- | --- | --- |
| 通用对照，1 个参数 | 通过，转交 1 个 | 返回 `-EINVAL`，未转交 |
| Q81A 声明，3 个参数 | 返回 `-EINVAL`，未转交 | 通过，转交 3 个 |

[通用驱动的调用方](https://github.com/gregkh/linux/blob/v6.18.71/drivers/iommu/arm/arm-smmu-v3/arm-smmu-v3.c#L4861-L4887)收到这个错误会结束该次设备探测。这里只执行了两个函数。没有载入内核模块、访问寄存器、创建设备映射或测试实际数据传输。**这能解释为什么直接套用通用驱动会遇到障碍，无法据此断言整机启动一定失败。**

### 可复用的 O3 实现

小米已经公开了独立的驱动实现。[参数转换函数](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/xr_mem/smmu_o3/xring_smmuv3.c#L3488-L3496)把整组参数交给内核，随后 [`get_ids_from_fwspec`](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/xr_mem/smmu_o3/xring_smmuv3.c#L3197-L3278) 对非 PCI 设备按三项一组解析。下面是源码核读结果，测试程序没有运行这些后续分组和映射操作。

| 位置 | 含义 | 厂商驱动怎样使用 |
| --- | --- | --- |
| 第一项 SID | 流标识 | 记录主设备的流，多组时检查是否相同。 |
| 第二项 SSID | 子流标识 | 每组分别保存，和 SID 一起选择[上下文描述符](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/xr_mem/smmu_o3/xring_smmuv3.c#L2904-L2919)。 |
| 第三项 `domain_id` | 厂商定义的域标识 | 多组时检查是否相同，非零时参与[设备分组](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/xr_mem/smmu_o3/xring_smmuv3.c#L3456-L3486)。 |

PCI 设备另有分支。按设备树中节点和上级总线的 `status` 过滤，45 组引用里有 43 组处于启用状态，其中 **35 组**的后两项至少有一项非零。直接删去这两项会丢信息。上述 UFS、USB 子节点、GPU 和显示控制器四组自身的后两项均为零，提供者仍声明每组有三项。这里统计的是静态声明，不能判断运行时哪些设备正在使用这些值。

[厂商构建描述](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/xr_mem/smmu_o3/BUILD.ddk#L5-L56)给出的目标是 `xring_smmu.ko`，引用 [Kconfig618](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/xr_mem/smmu_o3/Kconfig618#L1-L18)、公共头文件，以及 `xring_pkvm_smmu` 和 `xring_slc` 两个模块依赖。下一步应检查这些依赖能否在同一内核配置下构建，并确认启动时固件和内核各自管理哪些资源。没有证据表明只拷贝一个模块就可以在通用内核工作。这里额外链接的构建文件供读者查阅，不参与函数级编译。

## 从公开源代码验证板型

小米的[分支列表](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f5a2b56a8734c73bbf1b0992445f05997643a923/README.md#L269-L270)把 Pad 9 Pro Max 和 18 Fold 放在同一个 O3 分支。[构建清单](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-dts/xring_o3/Makefile)里有一个共享基础树，以及单独的平板和手机叠加层。我们分别编译这三份文件，用 `fdtoverlay` 将两种叠加层各自合到同一份基础树。核对根节点的型号、`compatible` 和启用的触控标记后，只有一份进入 Q81A 后续对照。

| 编译输入 | 触控标记 | 进入 Q81A 分析 |
| --- | --- | --- |
| O3 共享基础树 | 无 | 否 |
| 基础树 + [Q18 手机](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-dts/xring_o3/overlay/product/phone/phone_q18/xring_o3_q18_phone_overlay.dtso#L146-L156) | lhasa | 否 |
| 基础树 + [Q81A 平板](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-dts/xring_o3/overlay/product/pad/pad_q81a/xring_o3_q81a_pad_overlay.dtso#L306-L340) | yingtian | 是 |

这项判定只区分已固定的编译样本，不能识别手里的实物或证明可刷。编译未强制忽略错误，也未删节点。记录保留了 `dtc` 的警告分类。共享树中的 `idle_workaround` 和 Q81A 叠加层中的 `rt6160@75` 分别出现一次 `reg_format` 警告，后者在合并前出现。这些警告需要结合父节点解释，不能据此认定真机硬件有故障。本实验也没有复现厂商的完整构建或签名流程。

### 相同的内存总量仍可能有不同的保留区

将编译结果同 [UniXNU-XRING 的 OTA 静态摘要](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/research/comparison.json)核对。对方的[样本](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/research/ota.json)标为 `OS4.0.100.3.XBMCNXM`。第一轮使用项目的摘要。下方的[独立复核](#从同版公开-ota-复核设备树)另从小米的公开文件读取对应的设备树数据。

- 选定的 15 个字段相符，包括 4+4+2 个 CPU 的拓扑、PSCI 的 SMC 调用方式、定时器的 4 个 PPI、中断控制器和部分外设资源。
- [静态内存](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-dts/xring_o3/soc/xring_o3_basic.dts#L77-L86)有三段，大小分别为 2.5、4、1.5 GiB，合计 8 GiB。首尾跨度 65.5 GiB，其中有空洞。**这不能说明 16 GB 机型只能用 8 GiB**。真实容量、固件交接后各段归属与 Linux 可用内存都需要另测。
- 公开树的 42 个直接保留子节点中，30 个有固定区间，11 个按大小请求，1 个未给出这两项。固定区间中 24 个有 `no-map`。按半开区间核对，30 段均在静态内存段内，互不重叠。上游 O1 参考入口落在 `rsv_mem_memdump_reserve`，不能照抄。
- OTA 摘要共 44 个保留子节点。两者共有的 42 个节点在所选保留属性上相同。摘要额外列出 `rsv_mem_xhgs` 的一段 64 KiB 固定保留区和 `rsv_mem_slc_test` 的一项已禁用 64 MiB 动态申请。所以固定区间数从 30 变为 31。不能把两者差额都算作已占用，也不能把公开树直接当作启动时的完整内存图。参见 [Linux 对固件传入设备树的说明](https://docs.kernel.org/devicetree/usage-model.html)。

## 早期启动和外设分别差什么

从平板树选择 15 个硬件标识，在 Linux 6.18.71 源码包的 `drivers/`、`arch/arm64/`、`include/` 内流式扫描 39,982 个常规 `.c` 和 `.h` 文件。先统计完整引号字符串，再核对选定的注册函数或设备匹配表和引用该表的驱动。MiCode 部分仅检查清单中的指定文件。匹配成功只说明源码有相应入口。没有命中时仍可能存在宏拼接、其他匹配机制或树外模块。

| 起步顺序 | 这次核实的内容 | 还缺的证据 |
| --- | --- | --- |
| 先保留可观察的控制台 | [serial1](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-dts/xring_o3/soc/xring_o3_uart.dtsi#L30-L47) 指向厂商 UART，依赖两路时钟、一路复位。公开树的 `/chosen` 没有指定输出路径。 | 无法直接沿用 QEMU 的 PL011 配置。仍需确认固件可用的输出渠道。 |
| 仅从内存启动 | Linux 里能定位 [PSCI](https://github.com/gregkh/linux/blob/v6.18.71/drivers/firmware/psci/psci.c#L794)、[GICv3](https://github.com/gregkh/linux/blob/v6.18.71/drivers/irqchip/irq-gic-v3.c#L2378) 和 [ARM 架构定时器](https://github.com/gregkh/linux/blob/v6.18.71/drivers/clocksource/arm_arch_timer.c#L1187) 的注册位置。 | 板级初始化、CPU 启动、中断路由、定时器和内存归属待实测。 |
| 存储、输入和显示 | MiCode 里找到时钟、复位、UART、UFS、USB 控制器、显示控制器、DSI、SPI、触控和 SMMU 的 10 组匹配表及使用者。[UFS](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-dts/xring_o3/soc/xring_o3_ufs.dtsi#L15-L58) 还依赖七路时钟，触控挂在 SPI 15。 | 需要同版本的依赖、配置、供电和运行时验证。没有编译或载入完整硬件驱动。 |
| GPU 和 USB 子设备 | 在上述 Linux 扫描范围没有命中 `arm,mali-midgard` 和 `xring,snps,dwc3` 两个完整字符串。 | 仅凭名字无法确定 GPU 架构或可用驱动。USB 父控制器的匹配也不能证明子设备可用。 |

## 从同版公开 OTA 复核设备树

**固定保留区 30 和 31 的差异已经从原始数据重现。** 两个保留节点的差异在共享基础树中就存在，应用 Q81A 叠加层前后，所核对的保留属性各自没变。[复核脚本](firmware.py)没有用上游网站展示的节点数量代替解析结果。[独立记录](firmware.json)保留输入摘要、对照范围和汇总数字。

从 [UniXNU-XRING 记录的小米公开 OTA](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/research/ota.json) 读取同一版 `OS4.0.100.3.XBMCNXM`。复用 [OTA 清单解析器](../stock/ota.py)核对 ZIP 范围、机型、版本和已固定的元数据摘要。仅取 `vendor_boot` 第 32 个和 `dtbo` 第 0、1 个压缩操作，编号从零开始。三个操作合计 741,504 字节，加上已有的文件头和属性共 1,121,055 字节。逐个核对 [AOSP 清单](https://android.googlesource.com/platform/system/update_engine/+/refs/heads/main/update_metadata.proto)中的目标区间和 SHA-256，限制每个操作解压为 2 MiB。

1. 按[上游报告](https://github.com/Iristar16/UniXNU-XRING/blob/172ccb2909c1352cb81f8e34030038b12928eaea/research/board.json)的位置提示选取一个操作，独立找到其中唯一一个完整的 FDT 头和 275,590 字节的基础树。没有另取 `vendor_boot` 分区开头，因而未独立核验这个分区的头部字段。
2. 解读 [DTBO 目录](https://source.android.com/docs/core/architecture/dto/partitions)中的 11 个条目，按唯一板型 ID 找到索引 8 的 332,912 字节叠加层。只要求所选条目完整落入读取范围，没有提取全部条目的内容。
3. 用 `fdtoverlay` 在临时目录合并，核对型号、触控标志和属性。基础树、所选叠加层、合并树三份 SHA-256 都与上游对应记录一致。此处仅证明所读范围与样本一致，没有下载整个 OTA、校验整分区、验证厂商签名或确认某台平板正在使用哪一版。

| 核对项 | MiCode 编译样本 | OTA 样本 | 怎么理解 |
| --- | --- | --- | --- |
| 设备树路径数，含根和符号表等 | 4,193 | 4,266 | 共有路径的 `compatible`、`reg`、中断配置中核对的字段未变。多出的 73 个路径里 72 个在基础树已有。 |
| 固定保留区 / 动态申请 | 30 / 11 | 31 / 12 | 两边另各有一个未给出固定区间或申请大小的节点。 |
| 启用的 SMMU 提供者 | 8，均要求 3 个参数 | 8，均要求 3 个参数 | 两份树都能重现前述参数数量差异。 |
| `iommus` 引用总数 / 按状态启用数 | 45 / 43 | 49 / 47 | 新增四处的名称包含 `ftest`、`psmmu_test`、`smmu_dma_test` 和 `xring-auto,dpu-kms`。未证明相应驱动在运行。 |
| 启用引用中后两项至少有一项非零 | 35 | 37 | 两份树都包含不能仅用首项表达的参数。 |
| `-supply` 属性数 / 供电引用数 | 57 / 60 | 63 / 66 | 新增六个供电引用都来自 `xring-auto` 的两处显示描述。 |

设备树里的 `phandle` 是当前文件使用的引用编号。45 组共有的内存映射中有 38 组编号变化，57 条共有的供电属性原始数据全部有变化。按各自的引用表还原目标路径，再逐项比较附带参数，**共有的映射和供电指向全部相同**。这一步只认相应属性定义里的引用位置，避免把碰巧同值的普通数字也当作编号。UFS 上有九条属性原始值不同，在所选比较规则下都只差引用编号。串口 `serial1` 与别名未变。`/chosen` 的 `bootargs` 和 `bootargs_ext` 相同，两者都没有声明 `stdout-path`。运行时的固件仍可另传参数。

OTA 多出的 `xring-auto` 显示控制器和 DP 节点各与已有节点描述相同的 `reg` 区间。应先核对真正绑定了哪个驱动。不能从这些节点推断额外的硬件或运行冲突。`/lpctrl_rpc` 和 `/xctrl_cpu_debug` 少了原有的禁用标记，也需要运行记录才能判断用途。

仅在对照叠加后的树时新增的路径是 `/input_boost`，其中 `input-boost-ms` 为 100。这个数值不表示触摸延迟。[公开调度代码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/cpu_sched/walt/input-boost.c#L58-L75)读取 `sysctl` 参数，[另一套触控加速代码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/cpu_sched/touch_boost/touch_boost.c#L609-L615)匹配不同的名称。本次未建立这个属性与运行时频率之间的因果关系。

## 在电脑上复现

仓库根目录使用 Python 3.9 或更新版本。第一组命令离线验证已保存的记录和脚本，既不编译也不连接设备。

```sh
python3 -B -m continuity.board
python3 -B -m continuity.board.firmware
python3 -B -m unittest discover -s tests -p 'test_board*.py'
```

重新构建需要 Clang、`dtc` 和 `fdtoverlay`。本次 Mac 上使用 Apple Clang 21.0.0 和 DTC 1.8.1，Python 3.9.6 和 3.12.16 两轮得到相同的 JSON，三种设备树也逐字节相同。运行器只接受下列固定输入，直接处理本地源码，不执行厂商的构建脚本。

1. [MiCode b0fd01e](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/b0fd01e5735d1c276e360a7b68480d9f4309d43c) 中 [195 个文件](sources.txt)，按仓库相对路径置于 `.work/board/micode/`。只需要约 2.93 MB 原始文本。包含设备树及头文件、构建清单和 11 个驱动源文件。
2. [UniXNU-XRING 172ccb2](https://github.com/Iristar16/UniXNU-XRING/tree/172ccb2909c1352cb81f8e34030038b12928eaea) 的 `research/comparison.json`，放在 `.work/board/xring/research/`。
3. [Linux 6.18.71 源码包](https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.18.71.tar.xz)，沿用[已有的输入摘要](../../kernel/inputs.json)，保留压缩格式。

```sh
python3 -B -m continuity.board --run \
  --micode .work/board/micode --xring .work/board/xring \
  --linux .work/kernel/linux-6.18.71.tar.xz \
  --output .work/board/check.json --save-dtbs .work/board/trees
python3 -B -m continuity.board --verify .work/board/check.json
cmp .work/board/check.json continuity/board/observed.json
```

如果使用本实验室的工具缓存，可加 `--tools .work/tools/runtime` 指定包含 `bin` 和 `lib` 的目录。`--output` 和 `--save-dtbs` 都可省略，指定时必须使用全新路径。后者只为本机回放保留 `basic.dtb`、`pad-merged.dtb` 和 `phone-merged.dtb`。**这些文件只供离线研究，不要写入设备。** 公开仓库只保留分析程序、文本清单和汇总数据。

### 复现 OTA 对照

另备同一上游版本的 `research/board.json`。上一步生成的本地设备树将作为 MiCode 对照。下面的 `--fetch` 显式允许直接访问这一份小米公开 OTA，只接受五次固定范围的 HTTP 206 响应。只输出统计报告，临时设备树随实验结束清理。

```sh
python3 -B -m continuity.board.firmware --run --fetch \
  --xring .work/board/xring --dtbs .work/board/trees \
  --output .work/board/check-ota.json
python3 -B -m continuity.board.firmware --verify .work/board/check-ota.json
cmp .work/board/check-ota.json continuity/board/firmware.json
```

已有本地私有缓存时，将 `--fetch` 换成 `--chunks 目录`。需要五个固定范围文件 `header.src`、`properties.src`、`dtbo0.src`、`dtbo1.src`、`vendor_boot32.src`。缺少文件时停止，不会联网补齐。可同样用 `--tools` 指定 `fdtoverlay`。没有指定 `--run` 时只核对已有记录。

## 复现程序的耗时

同一台 Mac 上，约 148 MiB 的 Linux 源码包会解出 1.62 GB 数据。一次仅解压并统计字节的对照耗时 5.01 秒。原有的流式解压加源码扫描耗时 7.20 秒，改用系统 `bsdtar` 子进程仍需 6.90 秒。保留 Python 标准库的流式读取，不落盘展开源码。

更大的等待来自先等两种叠加层都完成才检查 Linux。现在 Q18 的独立编译与 Q81A 的分析同时进行，两者都通过才可输出。计时从读取输入到计算报告结束，包含编译、解压、扫描和 C 函数对照。相同输入各跑三次，每次都核对三份设备树及所有观测值。

| 调度方式 | 总耗时，秒 | 中位数，秒 |
| --- | --- | --- |
| 两个叠加层并行，等全部完成再查 Linux | 17.85、17.29、17.12 | 17.29 |
| 完成 Q81A 即查 Linux，最后收齐 Q18 对照 | 11.71、11.80、11.82 | 11.80 |

这台 Mac 上中位耗时缩短约 32%。这些数字只衡量电脑上的复现过程，无法推断平板启动速度或 Linux 性能。
