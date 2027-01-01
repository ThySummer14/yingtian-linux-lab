# 在 Android 上单独复查三项 Vulkan 能力

[iDroid #5241](https://github.com/tiann/iDroid/issues/5241) 的附件里，同一个 GPU 的 `shaderInt8`、`bresenhamLines`、`shaderDrawParameters` 在不同字段里出现相反的值。[探针](probe.cpp)把每次查询拆开，便于在同一系统、同一驱动上复查。它也用 `sysconf(_SC_PAGESIZE)` 读取当前 Android 进程看到的宿主页大小。

无需 root 或 APK。程序只创建 Vulkan 实例，枚举物理设备和扩展并读取属性，不创建逻辑设备或提交绘图任务。输出省略设备名、序列号、UUID 和驱动描述。只凭这些读数无法判定 HXNU 能否启动或绘图是否流畅。

## 编译与运行

在 macOS 上把 `NDK` 指向解压后的 [Android NDK](https://developer.android.com/ndk/guides/other_build_systems) r30。本次使用 30.0.16248370。从仓库根目录编译。

```sh
toolchain="${NDK:?}/toolchains/llvm/prebuilt/darwin-x86_64"
mkdir -p .work/features
"$toolchain/bin/clang++" --target=aarch64-linux-android30 -std=c++17 \
  -Os -Wall -Wextra -Werror -static-libstdc++ -Wl,-z,max-page-size=16384 \
  continuity/features/probe.cpp -lvulkan -o .work/features/feature-probe
"$toolchain/bin/llvm-readelf" --program-headers .work/features/feature-probe | grep LOAD
```

在已授权的 Android 11 或更新的 arm64 测试环境中，把编译好的文件放到可执行目录，进入该目录运行 `./feature-probe`。编译命令不会连接设备。ELF 的 `LOAD` 对齐值 `0x4000` 便于兼容 [16 KiB 页面](https://developer.android.com/guide/practices/page-sizes)，真实页大小看运行输出的 `page_size`，单位为字节。模拟器只能反映该模拟器的配置。

## 读结果

标准输出为逐行 JSON。首行 `kind=host` 给出 `page_size`、`loaderVersion` 和 `device_count`。之后每个 GPU 一行，含从零开始的 `index`、`vendorID`、`driverID`、`apiVersion`、`driverVersion` 和三项读数。版本号保留 Vulkan 返回的整数。设备顺序可能改变，多 GPU 时请核实驱动与数据来源，无法对应时保留未知。

| 字段 | 汇总结构 | 单项结构 `single` | 单独按扩展查询 |
| --- | --- | --- | --- |
| [shaderInt8](https://docs.vulkan.org/refpages/latest/refpages/source/VkPhysicalDeviceShaderFloat16Int8Features.html) | `core12` 要求 1.2 | 1.2 起 | `KHR` 要求 VK_KHR_shader_float16_int8 |
| [bresenhamLines](https://docs.vulkan.org/refpages/latest/refpages/source/VkPhysicalDeviceLineRasterizationFeatures.html) | `core14` 要求 1.4 | 1.4 起 | `KHR`、`EXT` 分别要求对应的 line_rasterization 扩展 |
| [shaderDrawParameters](https://docs.vulkan.org/refpages/latest/refpages/source/VkPhysicalDeviceShaderDrawParametersFeatures.html) | [`core11` 汇总结构在 1.2 引入](https://docs.vulkan.org/refpages/latest/refpages/source/VkPhysicalDeviceVulkan11Features.html) | 1.1 起 | 无单独的 KHR 查询结构 |

探针要求实例和设备均支持 Vulkan 1.1 才读取这些特性，随后根据[应用声明和物理设备的版本](https://docs.vulkan.org/refpages/latest/refpages/source/VkApplicationInfo.html)及设备公布的扩展选择查询。每次 [vkGetPhysicalDeviceFeatures2](https://docs.vulkan.org/refpages/latest/refpages/source/vkGetPhysicalDeviceFeatures2.html) 只挂一个附加结构，分别以假和真初始化再读两次。提升进核心规范的扩展别名可能共享同一 `sType`，因此多个相同结果只能说明重复读取一致。

- `true` 或 `false` 表示驱动两次返回相同的有效值。
- `null` 表示缺少查询条件、驱动未填写、两次不一致或返回值无效。缺少扩展名称时，核心路径仍可能返回 `true`。
- 若汇总和单项结构仍有冲突，请保留各路原值与原始检查结论。避免投票或覆盖已有记录。

退出码 `0` 表示查询流程完成，设备数可以为零。退出码 `2` 表示系统页读取或 Vulkan 调用出错，保留已获取的字段并检查标准错误。

## 在六组安卓模拟器上复测

[模拟器脚本](avd_lab.py)另用 NDK r30 的 `-O2` 编译同一份源码。它只在自己新建的 AVD 中运行，逐个核对页大小、GPU 数量、实际渲染器和 `cmd gpu vkjson`。程序先在内存中确认版本和厂商字段一致，再记录三项能力和实验配置。它还在同一设备上独立调用[82 项只读核对](../vulkan.zh-CN.md)，记录符合条件的项目数与有疑问的字段名。[脱敏记录](../evidence/features.json)不含系统的原始 Vulkan 报告。

在 4 KiB 和 16 KiB 两种环境里，宿主图形转发与 lavapipe 对三项能力均有支持读数。SwiftShader 的 `shaderInt8`、`shaderDrawParameters` 为假，`bresenhamLines` 的 EXT 查询为真。三者均报告 Vulkan 1.3，`core14` 未执行。单独查询与这些模拟器的导出读数一致。Mali 上三组别名冲突尚未复核。

从仓库根目录运行 `python3 -B -m continuity.features.avd_lab` 即可离线核对。现场复测需[模拟器、NDK 和两个系统镜像](../graphics/README.zh-CN.md#准备运行环境)，不需要 HXNU 归档。使用 `python3 -B -m continuity.features.avd_lab --image-16k "$image16" --output .work/probe-results.json` 输出一份新记录。
