# Vulkan 上传、间接缓冲区和图像能用哪种内存

**先看具体资源的掩码，再看属性表。** 在这次六组模拟器中，内存类型 0 和 1 都带有设备本地属性，但所有七项资源的掩码都是 `0x2`，只允许类型 1。选属性表中第一个设备本地类型会选错。这个例子说明了为什么单看 `cmd gpu vkjson` 的属性表还不够。

这里测量 Android 应用进程通过系统 Vulkan 加载器看到的普通资源。没有运行小米硬件、Linux 容器、MaliBridge 或 iDroid。[上轮 MaliBridge 分析](../memory_types/README.zh-CN.md)的上报来自另一台 O3 手机。桥接客户端、服务端和 Android 驱动的内存表可能不同，外部句柄还会改变条件，不能把其中一张表的位号拿到另一张表上绑定。

## 两种运行方式

[探针](probe.cpp)要求 Vulkan 1.1 和图形队列。它在 Android 用户空间逐个枚举 Vulkan 设备，不打印设备名、厂商、驱动版本、UUID 或序列号。输出是逐行 JSON，首行标明当前进程的页大小、模式和设备数，后续每行独立描述一台 Vulkan 设备。编号从 0 开始，只对该次运行有效。

- 默认模式创建逻辑设备与普通资源，查询每项的 `memoryTypeBits`、分配大小、对齐、专用分配要求和当前设备的 `propertyFlags`。此模式不调用 `vkAllocateMemory`，不绑定资源或提交命令。
- 显式指定 `--readback` 才会选择候选、分配、绑定并读回合成数据。没有满足本实验条件的候选时跳过对应路径。每个资源最多分配 16 MiB。结果为 `null` 表示没测，`0` 表示已比较且没有差异，正数表示两轮合计不同的字节数。

| 输出键 | Vulkan 用途 | 读回模式下的操作 |
| --- | --- | --- |
| `storage` | `STORAGE_BUFFER` | 只查要求 |
| `upload` | `TRANSFER_SRC` | CPU 写入，作为图像复制源 |
| `indirect` | `INDIRECT_BUFFER` | CPU 写入、取消映射、重新映射比较 |
| `indirect_dst` | `INDIRECT_BUFFER \| TRANSFER_DST` | 从图像复制后由 CPU 比较 |
| `uniform_texel` | `UNIFORM_TEXEL_BUFFER` | 只查要求 |
| `download` | `TRANSFER_DST` | 从图像复制后由 CPU 比较 |
| `image` | `TRANSFER_SRC \| TRANSFER_DST \| SAMPLED` | 两路复制共用的中间图像 |

六个缓冲区各 65,536 字节。图像为 128×128 RGBA8 UNORM，最优平铺、单层、单级、单采样。两轮使用互为按位取反的图案。纯 `indirect` 没有复制用途，仅检查 CPU 重新映射。增加 `TRANSFER_DST` 之后重新创建资源和查询掩码，才执行[从图像复制](https://docs.vulkan.org/refpages/latest/refpages/source/vkCmdCopyImageToBuffer.html)。这三条检查都没有执行间接绘制。

## 如何选择和核对

1. [VkMemoryRequirements](https://docs.vulkan.org/refpages/latest/refpages/source/VkMemoryRequirements.html) 中第 i 位为 1，才允许当前资源使用同一物理设备属性表的第 i 项。遵守[缓冲区绑定 01035](https://docs.vulkan.org/refpages/latest/refpages/source/vkBindBufferMemory.html)和[图像绑定 01047](https://docs.vulkan.org/refpages/latest/refpages/source/vkBindImageMemory.html)。即便另一个类型的属性更合适，也不额外补位。
2. 候选仅含[标准内存属性](https://docs.vulkan.org/refpages/latest/refpages/source/VkMemoryPropertyFlagBits.html)的低四位。排除惰性、受保护及其他特殊属性，不导入或导出外部句柄。图像选择第一个允许的设备本地类型。需映射的缓冲区优先选第一个 CPU 可见且一致的类型，其次选第一个 CPU 可见类型。每个资源独立分配，按驱动返回的大小和零偏移绑定。若[要求专用分配](https://docs.vulkan.org/refpages/latest/refpages/source/VkMemoryDedicatedRequirements.html)，附带对应对象。
3. 非一致内存以完整映射范围执行[写后刷新](https://docs.vulkan.org/refpages/latest/refpages/source/vkFlushMappedMemoryRanges.html)和[读前失效](https://docs.vulkan.org/refpages/latest/refpages/source/vkInvalidateMappedMemoryRanges.html)。提交前完成 CPU 写入，图像写后用屏障切到复制源，复制结果通过传输写到主机读的屏障，再[等待队列完成](https://docs.vulkan.org/refpages/latest/refpages/source/vkQueueWaitIdle.html)后比较。
4. [离线检查器](__main__.py)按每行自己的属性表重算选择，检查绑定、跳过和读回是否相符。它拒绝跨表位号和重复字段。只核对给定记录内部的一致性，无法证明记录来源或图像最终显示正确。

## 本轮实测

在 Android 37.2 ARM64 临时模拟器中，依次运行默认查询和显式读回。每组的两份要求一致，属性表与对应 `cmd gpu vkjson` 一致，均为 `[0x1, 0xf]`。两种页大小得到相同的资源要求。表中数值均以字节计，完整结果在 [observed.json](observed.json)。

| 模拟器图形设置 | 缓冲区对齐 | 图像分配大小 | 图像对齐 |
| --- | --- | ---: | ---: |
| host | 256 | 66,048 | 2,048 |
| SwiftShader | storage 和 uniform_texel 为 256，其余 16 | 65,536 | 16 |
| Lavapipe | 64 | 65,536 | 64 |

三种设置各测 4 KiB 和 16 KiB 页，共 42 组资源条件，30 次合法绑定。24 次图像复制读回与 12 次纯间接缓冲区 CPU 重映射各比较 65,536 字节，差异均为 0。没有实测非一致内存、强制专用分配或缺少合适候选的驱动。相关边界使用离线合成记录检查。不能据此判断零拷贝、帧率、O3 的外部内存支持或应用兼容性。

## 复现与以后核对平板

从仓库根目录运行。前两条只查本地记录，无需 Android SDK 或 Vulkan。第三条只读一份已有的探针标准输出，不接收系统 `vkjson` 或混合日志。

```sh
python3 -B -m continuity.maskprobe
python3 -B -m unittest discover -s tests -p test_maskprobe.py
python3 -B -m continuity.maskprobe --inspect probe.ndjson
```

要自行复查 ARM64 Android 11 或更高版本的测试环境，可在 macOS 把 `NDK` 指向已解压的 Android NDK r30（30.0.16248370），单独编译。四个 ELF LOAD 段均应按 0x4000 对齐。

```sh
tc="${NDK:?}/toolchains/llvm/prebuilt/darwin-x86_64/bin"
work="$(mktemp -d)"
"$tc/clang++" --target=aarch64-linux-android30 -std=c++17 -Os -static-libstdc++ \
  -Wall -Wextra -Werror -Wl,-z,max-page-size=16384 \
  continuity/maskprobe/probe.cpp -lvulkan -o "$work/probe"
"$tc/llvm-readelf" -l "$work/probe" | grep LOAD
```

在已获授权、能运行该二进制的测试环境中，先执行 `./probe`，如需读回再单独执行 `./probe --readback`。每次仅保存标准输出到独立新文件。退出码 0 表示流程完成，仍要看是否跳过。退出码 2 表示参数或 Vulkan 调用出错，3 表示发现字节差异。这里没有在真机运行上述操作。

完整模拟器实验使用 Apple Silicon、Python 3.12 和[现有隔离环境](../../deploy/lab/README.md#android)。[运行器](live.py)只面向它自己新建并核验的临时 AVD，不接受设备选择参数。并行实验可通过 `--vm-lock` 指向同一把目录锁，每台模拟器退出后释放。输出需指定新文件。

```sh
export ANDROID_HOME="$PWD/idroid/.work/phase2/tools/android"
export PATH="$ANDROID_HOME/platform-tools:$PATH"
image16="$ANDROID_HOME/system-images/android-37.2/google_apis_ps16k/arm64-v8a"
python3 -B -m continuity.maskprobe --run --image-16k "$image16" --output .work/maskprobe.json
python3 -B -m continuity.maskprobe --verify .work/maskprobe.json
```

省略 `--image-16k` 时只测 4 KiB，核对该报告时在 `--verify` 后额外加 `--only-4k`。模拟器基线用于识别环境变化，平板应使用 `--inspect` 单独判断。
