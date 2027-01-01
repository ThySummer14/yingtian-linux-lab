# HackiOS XNU 在 yingtian 上的先决条件和桌面回放

**先保留 HyperOS。** 这次把上游小屏测试扩展到平板分辨率和四指输入。实验在 Apple Silicon Mac 上编译 C/C++ 并回放合成事件。没有启动 XNU、Apple 用户空间或零售平板。离线判断一份部署助手扫描记录可看[设备检查](../eligibility.zh-CN.md)。

## 三个会改变方案的条件

1. **启动方式。** [直接启动的适配指南](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/doc/porting/chipsets.md)依赖 Qualcomm 的硬件接口。对 O3 更有参考价值的是 [GSI](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/doc/gsi/gsi.md#L1-L10)，它让 XNU 作为进程运行在手机原有的 Linux 内核上。作者的 [2027-01-01 测试镜像](https://github.com/oosexgang/hxnu-mainline-kernel/releases/tag/gsi-27.2-20270101)要求已解锁的 Bootloader，并提示可能无法启动或反复重启。这是 iOS 实验，对 macOS、iPadOS 或锁定的国行机没有给出可启动的证据。
2. **主机页大小。** [启动器](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/host/launcher.c#L976)读 Linux 页大小。[XNU 启动检查](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/osfmk/gsi/gsi_start.c#L264-L268)要求和机器页一致，这版 [GSI 映射](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/osfmk/gsi/gsi_mmu.c#L40)按 4096 字节设计。16 KiB 宿主会撞上这个条件。小米 [user 构建规则](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-configs/6.18/kleaf/xring_build.bzl#L144-L150)可选择 4、16、64 KiB，要看实际扫描里的 `page_size`。即使是 4096，也只满足这一项。
3. **GPU 接口。** [yingtian 构建](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-configs/6.18/o3_yingtian/BUILD.bazel#L44-L61)继承了 [O3 的 CSF 配置](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-configs/6.18/o3_udp/ddk.defconfig#L382-L386)。[小米驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/gpu/arm/avalon_r56p0-15bet0/midgard/include/uapi/gpu/arm/midgard/mali_kbase_ioctl.h#L22-L34)选用 CSF [1.39](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/gpu/arm/avalon_r56p0-15bet0/midgard/include/uapi/gpu/arm/midgard/csf/mali_kbase_csf_ioctl.h#L148-L164)，[版本查询编号为 52](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/gpu/arm/avalon_r56p0-15bet0/midgard/include/uapi/gpu/arm/midgard/csf/mali_kbase_csf_ioctl.h#L634)。上游直连路径用的是 [JM 11.35 和编号 0](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/gpud/kbase/mali_kbase_uapi.h#L13-L69)，而且[检查主版本 11](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/gpud/kbase.cpp#L255-L271)。两代提交接口不同，改版本号不能解决问题。作者还[说明专用的 Mali 绘图插件未包含在这里](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/doc/gsi/gsi-internals.md#L521-L526)。厂商 Vulkan 仍值得独立试验。

**版本边界。** 发布标签指向 `common@94eea72`，该分支[没有 GSI 启动器](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/README.md#L106-L113)。我们另取 `gsi@63930c3`。对照的八份内核端文件中，五份内容相同，其余三份仅块注释不同。[发布说明](https://github.com/oosexgang/hxnu-mainline-kernel/releases/tag/gsi-27.2-20270101)提到扫描多张 DRM 卡和 128 MB 回退。所查 [GSI 启动器](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/host/launcher.c#L751-L755)和[显示实现](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/host/display.c#L1027-L1050)只尝试单个 DRM 路径，[Vulkan 自动候选](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/gpud/vulkan.cpp#L404-L413)为 384、256、192 MB。以下结果只覆盖固定源码。

## mini 上跑通了什么

| 回放 | 实测与限制 |
| --- | --- |
| [显示](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/tests/gsi_display_test.c#L381-L510) | 保留上游小屏用例，再分别给出 3408×2272 和 2272×3408 的虚拟面板。每个方向检查了 24 次模拟 DRM 图像，另有 9 次模拟 SurfaceFlinger 帧接收。每个方向各有一次硬件拒绝缩放、[CPU 复制放大](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/host/display.c#L1399-L1414)。接收计数无法证明物理面板亮起。 |
| 图像反例 | 用帧号与像素坐标共同编码图案，¾ 尺寸的两种帧分别按每行 10240、6912 字节存放，包含行尾填充。将横屏第 3 帧（编号 2）右下角的一个像素改错，单独回放按预期失败，报告错 1 像素。 |
| [触屏](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/bsd/dev/gsi/gsi_input.c#L139-L177) | 用[已有纵向触轴模型](../../comparison/guest/gestures.py#L92-L108)，同时按下四角，漏报后恢复三指，再模拟无法读取状态，检查所有手指抬起及中心重新点按。13 条事件逐条吻合。没有测焦点笔、压感或拒掌。 |
| [帧调度](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/tests/display_pace_test.cpp) | 上游 9 个场景通过。按 60、90、120、144 Hz 四种模拟时钟，暂停提交 10 秒后，第一帧均排在两次刷新以内。它只验证时序计算，系统休眠、面板断电、背光及触控恢复仍待实机验证。 |
| [GPU 通道](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/tests/gsi_gpu_test.cpp)与[设备模拟](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/tests/gsi_drivers_test.c) | 11 个 GPU 场景通过，使用模拟 IOKit 和模拟 GPU 服务。设备测试原样首跑通过了 18/19，`modem_data` 异常终止。仅在测试副本给发送回读单独分配足够的空间后，19 个场景通过。上游驱动未改，蜂窝模拟结果不代表平板有蜂窝功能。 |

## 能铺满屏幕，图形还保持比例吗

[上游帧缓冲实现](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/iokit/Kernel/MiniIOMobileFramebuffer.cpp#L38-L48)按 iPhone 的逻辑画布映射到物理屏幕，[画布延展条件](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/iokit/Kernel/MiniIOMobileFramebuffer.cpp#L759-L772)面向更高的竖屏。我们单独编译其 [`panelSpan()`](https://github.com/oosexgang/hxnu-mainline-kernel/blob/94eea72791a46ef45beed8cf144c044858704dd1/iokit/Kernel/MiniIOMobileFramebuffer.cpp#L2179-L2190)，测一个居中的 100×100 方块映射到 3408×2272 横屏后的尺寸。

| 输入画布 | 直接铺满 | 我们试算的等比显示区域 | 区域内方块 |
| --- | --- | --- | --- |
| [备用手机尺寸](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/host/tree.c#L91-L95) 1125×2436 | 302×93 | 1050×2272，左右各留 1179 | 94×93 |
| 假设上层转为 2436×1125 | 139×201 | 3408×1574，上下各留 349 | 139×140 |
| [3∶2 对照](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/scripts/hypr/monitors.lua#L4) 1704×1136 | 200×200 | 3408×2272 | 200×200 |

只转横屏仍有拉伸。我们先试算居中、等比、宽高取偶数的方案，点在留白处时忽略该点，点在显示区域内时按同一范围换算。方块两边最多差 1 像素。这个几何模型没有接入系统合成器，实际镜像使用的画布和上层转向仍需确认。3∶2 对照也不能证明 iOS 能直接用这个布局。

## 为什么上机后要先点四角

[选屏函数](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/host/input.c#L49-L80)会给横纵比相符的触屏更高分。我们的 `Xiaomi_Touch_Input_0` 模型同向得 22 分，纵向触轴配横屏得 19 分。假设还出现第二个同向直触设备，它得 20 分，可能反超内屏。这个竞争设备只存在于反例中。

[Omarchy](https://github.com/omacom/omarchy/blob/854aa42cf152c425b29e6eb726f00012027e9c99/default/android/xiaomi-yingtian/usr/lib/loa/autorotate.py#L39-L45)和 [BoomJY](https://github.com/BoomJY/MiPad9_PM_Omarchy_InBLLock/blob/aa31162033b2742ee28d9b587c0bdc806160958c/prebuilt/rootfs/usr/local/lib/o3-tablet/touch-gestures.py#L95-L107)为横屏的原始触控方向做了变换。GSI [设备树](https://github.com/oosexgang/hxnu-mainline-kernel/blob/63930c348c4f4274aa4d85f96084ba36cde1b33d/gsi/host/tree.c#L258-L262)里显示旋转为零，所查触控驱动分别归一化两个轴。后续界面层还可能旋转。我们把实测的五个模拟落点按四种方向重排，校准函数依次识别出 `3、0、1、2`。这验证了校准方法，无法预测某台实机最终落点。

以下示例只接收人工给出的原始坐标。`--x`、`--y` 各是传感器的最小和最大值，五对点按屏幕左上、右上、右下、左下、中心排列。

```sh
python3 -m continuity.port.alignment --x 0 2271 --y 0 3407 2271 0 2271 3407 0 3407 0 0 1135 1703
```

示例返回候选变换 `3`。每个方向允许每轴偏离目标最多量程的 6%，这是本实验选的容差。缺少采样点、坐标越界、镜像或中心偏差过大都会被拒绝。程序不读取输入设备，不修改任何配置。

## 复现

仓库根目录运行。单元测试只需 Python 3.9 以上版本。完整回放在 macOS arm64、Apple Clang 21 下验证。`--fetch` 临时下载两个 GitHub 源码归档和四个源文件，核对内容散列，只编译主机测试。不会执行上游脚本或下载系统镜像。

```sh
python3 -m unittest discover -s tests -p test_hxnu_port.py
python3 -m continuity.port.run --fetch
```

离线复跑用 `python3 -m continuity.port.run --sources 路径`，目录内需有 [kernel.tgz](https://codeload.github.com/oosexgang/hxnu-mainline-kernel/tar.gz/94eea72791a46ef45beed8cf144c044858704dd1)、[gsi.tgz](https://codeload.github.com/oosexgang/hxnu-mainline-kernel/tar.gz/63930c348c4f4274aa4d85f96084ba36cde1b33d)、[gsi_modem.c](https://github.com/oosexgang/hxnu-modem-engine/blob/82001e0dda82970f44f74f47e6aae6321c7a58d3/kernel/gsi/gsi_modem.c)、[gsi_modem.h](https://github.com/oosexgang/hxnu-modem-engine/blob/82001e0dda82970f44f74f47e6aae6321c7a58d3/kernel/protocol/gsi_modem.h)、[mali_kbase_ioctl.h](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/gpu/arm/avalon_r56p0-15bet0/midgard/include/uapi/gpu/arm/midgard/mali_kbase_ioctl.h) 和 [mali_kbase_csf_ioctl.h](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/b0fd01e5735d1c276e360a7b68480d9f4309d43c/xring-modules/drivers/gpu/arm/avalon_r56p0-15bet0/midgard/include/uapi/gpu/arm/midgard/csf/mali_kbase_csf_ioctl.h)。保存文件时使用链接文字所列的文件名。程序将输出与[记录](results.json)逐项比对。
