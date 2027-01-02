# 两份 Vulkan 报告能说明什么

[iDroid 0.15.2](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/README.md) 的直接 Vulkan 路径需要 `shaderInt8`、`bresenhamLines`、`shaderDrawParameters`。我们实际运行了打补丁后的 Rust 判定函数。只要其中任意一项确实不支持，常规和 `small` 模式都会拒绝该设备。

[玄戒 O3 公开报告 #5241](https://github.com/tiann/iDroid/issues/5241) 中，[原有 82 项](../vulkan.zh-CN.md)有 79 项读数满足要求，上述 3 项在同一份报告里各有相反读数。我们用 Android 开源代码和模拟数据复现了这种现象。**仍需在同一台平板、同一次启动中运行独立探针。** 公开报告本身无法证明这台平板能否出图，也不能确定宿主页大小。

## 离线核对

准备同一轮的 `cmd gpu vkjson` 原文和[独立探针](../features/README.zh-CN.md)正常退出时的标准输出。只在本地使用。原文可能含设备标识，不要放入仓库或公开贴出。`deploy scan` 的精简 `device.json` 缺少这些原始读数。v0.2.0 的即时报告和 `plan.json` 在本轮拿到完整数据时会给出分类。便携入口为 `python3 yingtian.pyz gpu-check --vkjson device.vkjson --probe probe.ndjson`。

在本仓库根目录，把两份文件的路径传给下面的命令。

```sh
python3 -B - /path/to/device.vkjson /path/to/probe.ndjson <<'PY'
import json, sys
from pathlib import Path
from continuity.crosscheck import crosscheck

report = crosscheck(*(Path(p).read_bytes() for p in sys.argv[1:]))
print(json.dumps(report, ensure_ascii=False, indent=2))
PY
```

[核对模块](../crosscheck.py)接受 UTF-8 字节或字符串，输入分别限 4 MiB 和 64 KiB。它不联网、不调用 ADB、不写文件。输出省略名称、版本值、厂商代码和持久标识。格式错误会抛出固定文案的 `deploy.common.Problem`。

- `paired` 和 `probe_count` 表示配对数和探针声明的设备总数。`devices` 沿用 vkjson 顺序。匹配要求加载器版本、设备总数一致，且厂商、物理设备 Vulkan 完整版本、驱动 ID、驱动完整版本四项能唯一对应。相同的序号不能替代这些条件。`pairing` 为 `matched` 才作交叉对照。
- `vulkan` 保留原分类。`checks` 逐项保留系统结论 `vkjson`、探针结论 `probe` 和独立读数 `readings`。`observed` 表示读到支持，`below` 表示读到不支持。`agreement=agree` 包括双方都不支持。`disagree` 表示两份报告相反，`conflict` 表示至少一份报告自身有矛盾。`unknown` 表示不足以判断，`unpaired` 表示不能合并。独立探针不会改写原始冲突。
- 设备 Vulkan 1.3 上，线条绘制的 `core14` 和 `single` 通常为 `null`。按本版运行时使用的 EXT 入口核对。适用入口应该有值却读不到时保留未知。`conditional` 单列下文的额外条件和边界，不计入原来的 82 项。

### 配对能把哪些问题拦下来

用 [6 组隔离 AVD 同类配置](../features/README.zh-CN.md#在六组安卓模拟器上复测)重新采集，逐份核对并互换。下表两种页大小的结果相同，每行各覆盖 4 KiB、16 KiB 一次。

| 图形后端 | 82 项有支持读数 | 双方都支持 | 双方都不支持 |
| --- | ---: | --- | --- |
| host | 82 | 三项 | 无 |
| lavapipe | 82 | 三项 | 无 |
| SwiftShader | 72 | `bresenhamLines` | `shaderInt8`、`shaderDrawParameters` |

共 18 次交叉对照，14 次都支持，4 次都不支持。6×6 个组合里，24 个跨后端的组合全部拒配。这些后端恰好报告相同驱动 ID、驱动版本和 API 版本，厂商字段能将它们分开。

**配对无法证明来自同一台设备或同一次启动。** 同一后端在两种页大小下生成的完整 vkjson 逐字节相同。6 个同后端跨页大小的组合仍可匹配。`page_size` 只来自探针，采集来源不同请重新采集。它不能替代 [HXNU 的独立核对](../eligibility.zh-CN.md)。

## 为什么不能用多数票消除冲突

[AOSP Android 17 QPR2 的 vkjson_instance.cc](https://android.googlesource.com/platform/frameworks/native/+/593e3052380a5890d9c5fcefcda1e7275f6a2c01/vulkan/vkjson/vkjson_instance.cc) 在构造 Vulkan 查询链时把新项插到最前面。[导出器](https://android.googlesource.com/platform/frameworks/native/+/593e3052380a5890d9c5fcefcda1e7275f6a2c01/vulkan/vkjson/vkjson.cc)随后分别保存这些字段。下表每对的结构类型 `sType` 相同。[Vulkan 对 pNext 的要求](https://docs.vulkan.org/spec/latest/chapters/fundamentals.html#validusage-pNext)通常禁止在同一链上重复放入同类型结构，包括别名。

| 功能 | 首次成对查询时在前的字段 | 同类型的后一个字段 | #5241 |
| --- | --- | --- | --- |
| [shaderInt8](https://github.com/LineageOS/android_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/vulkan/vkjson/vkjson_instance.cc#L2799-L2812) | `float16Int8FeaturesKHR` | `shaderFloat16Int8FeaturesKHR` | 1 / 0 |
| [bresenhamLines](https://github.com/LineageOS/android_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/vulkan/vkjson/vkjson_instance.cc#L2542-L2550) | `lineRasterizationFeaturesKHR` | [`lineRasterizationFeaturesEXT`](https://github.com/LineageOS/android_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/vulkan/vkjson/vkjson_instance.cc#L1801-L1809) | 1 / 0 |
| [shaderDrawParameters](https://github.com/LineageOS/android_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/vulkan/vkjson/vkjson_instance.cc#L3867-L3875) | `shaderDrawParametersFeatures` | `shaderDrawParameterFeatures` | 1 / 0 |
| [nullDescriptor](https://github.com/LineageOS/android_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/vulkan/vkjson/vkjson_instance.cc#L2731-L2737) | `robustness2FeaturesKHR` | [`robustness2FeaturesEXT`](https://github.com/LineageOS/android_frameworks_native/blob/593e3052380a5890d9c5fcefcda1e7275f6a2c01/vulkan/vkjson/vkjson_instance.cc#L2071-L2077) | 1 / 0 |

[离线实验](aliases.cpp)直接调用 AOSP 的 `VkJsonGetDevice`，把驱动替换成两种假实现。两次都把四种能力设为真，也都触发五次功能查询。每次填满同类型的所有结构会得到四对 `1/1`。每次只填写该类型的第一个结构，会得到四对 `1/0`，同时前三项的核心读数仍然全为真。结果与公开样本的这些字段相同。我们无法确认小米 ROM 使用了这份代码，也没有实测 Mali 驱动如何处理重复结构。

本次只在内存核对 [#5241 附件](https://github.com/tiann/iDroid/issues/5241) 中的 `vkjson-xring-o3.json`。ZIP 的 SHA-256 为 `aadf123a20dc163c71508171b56ed9c2965b78acf51b9a317215daf1d02e8e61`，该文件为 `d66a63a71884d9709d7d4c5a12dccfe5cfbe9d58355172a77343f099dcfe0240`。没有配套独立探针，三项按未配对处理。

## 另外三处边界

1. `nullDescriptor` 是可选功能。该版运行时只查询 `VK_EXT_robustness2`。启用原生空描述符能减少一个描述符。颜色附件上限为 8 时，`maxPerStageUpdateAfterBindResources` 至少需 393224 或 393225，`maxUpdateAfterBindDescriptorsInAllPools` 至少需 417216 或 417217。仅较低的两个精确边界会因这个开关改变结论。公开样本分别为 8388608、4294967295，两种门槛都满足。此冲突单独列在 `conditional.conflict`，三项探针没有查询这第四项。
2. 驱动若列出 `VK_KHR_portability_subset`，还要满足五项功能。当前 AOSP 未必导出这些字段，工具仅在 `portabilitySubsetFeaturesKHR` 有明确读数时判断支持与否。公开样本没有列出这个扩展。
3. 设备列出的内存类型可能有合适的类型，但具体缓冲区未必能用上。实测原始 `choose`，当测试掩码禁止使用唯一的 Shared 类型时，条件检查先通过，随后内存选择失败。实际的 `memoryTypeBits` 与描述符布局支持仍需创建逻辑设备后查询。此处仅模拟掩码变化，没有观察到真机失败。

## 复现实验

常规单测使用标准库，从仓库根目录运行 `python3 -B -m unittest discover -s tests -p test_crosscheck.py`。下面两项研究实验独立运行，部署助手不依赖它们。

### AOSP 查询链

在 macOS 将 `AOSP` 指向包含固定版本 [vkjson.h](https://android.googlesource.com/platform/frameworks/native/+/593e3052380a5890d9c5fcefcda1e7275f6a2c01/vulkan/vkjson/vkjson.h) 和上文 `vkjson_instance.cc` 的本地目录，`NDK` 指向 Android NDK r30。先核对 SHA-256，再用宿主编译器构建。实验不链接 Vulkan 驱动。

```sh
set -eu
(
  cd "$AOSP"
  shasum -a 256 -c <<'HASH'
f2744665b9a6626925393d8b19c4d0bac5ae851740a4683d4ffefc93c915c25f  vkjson.h
20ddc3c16a70ea6d173027c87f87429645faee90d1dac08b029c31e7d3427002  vkjson_instance.cc
HASH
)
mkdir -p .work
out=$(mktemp -d .work/alias.XXXXXX)
inc="$NDK/toolchains/llvm/prebuilt/darwin-x86_64/sysroot/usr/include"
ln -s "$inc/vulkan" "$out/vulkan"
ln -s "$inc/vk_video" "$out/vk_video"
clang++ -std=c++17 -Wall -Wextra -Werror -I "$AOSP" -I "$out" \
  continuity/limits/aliases.cpp "$AOSP/vkjson_instance.cc" -o "$out/replay"
"$out/replay"
```

### 原始 Rust 门槛

使用 [iDroid 固定的上游源码](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/sources.lock)和[补丁顺序](https://github.com/tiann/iDroid/blob/416b5ad430f1c04372f9f898c2e93a744d14bb53/gpu/patches/metal2vulkan/series)。把 `M2V` 指向受信任、打过补丁并已编译宿主单测的 `metal2vulkan` 根目录，使用与缓存相同的 `rustc`。在同一修订的新源码副本里，先把[固定的 Cargo 锁文件](../../idroid/phase2/locks/metal2vulkan.lock)用作根目录的 `Cargo.lock`。如果已有锁文件，先比较内容，保留原件。空缓存需要先[准备 Cargo 依赖](../../idroid/phase2/REPRODUCE.md)，其中 `gpu_tests.py --fetch` 只覆盖部分宿主依赖。缓存齐备后，进入这份源码副本运行 `cargo test --offline --locked --lib -p metal2vulkan-runtime --no-run`，确认生成 `target/debug/deps`。

从仓库根目录运行 `python3 -B continuity/limits/replay.py "$M2V"`。[脚本](replay.py)核对 `floor.rs` 和原测试夹具的摘要，只在当前目录下的临时副本加入[四个对照测试](floor_cases.rs)，复用本机构建的依赖。这次四个测试均通过。三项争议功能的八种组合在常规和 `small` 下分别执行，共十六次。另三组分别覆盖描述符临界值、可移植性子集和缓冲区内存掩码。实验既不加载 GPU，也不修改原始缓存。
